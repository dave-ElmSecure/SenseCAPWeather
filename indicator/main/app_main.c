// Entry point — mirrors the boot-time role WeatherStationApp.swift and
// DashboardView.swift's .task together play on iOS: load/obtain
// credentials, then poll SenseCAP (and Open-Meteo, for the Air Quality
// tile) on a fixed cadence and keep the dashboard's tiles current.
//
// Boot sequence:
//   1. nvs_flash_init() + credentials_store_init() +
//      unit_preferences_store_init()/unit_preferences_init() +
//      theme_store_init() + history_cache_init()
//   2. display_init() — runs before Wi-Fi deliberately: this app has
//      nothing else that can put anything on screen, so if step 3 below
//      fails/hangs, the display should already be up rather than staying
//      dark with no way to tell why (see the "beeps once, blank screen"
//      failure this ordering fixes — display_init() never ran because
//      the previous ordering's wifi_connect() stub aborted the whole app
//      first via ESP_ERROR_CHECK). display_set_theme() with the saved
//      (or default) appearance runs right after, so the first thing
//      shown is already in the right theme.
//   3. Wi-Fi station mode connect (see wifi_connect() below — a
//      menuconfig-set-SSID bring-up stand-in, not real pairing yet; see
//      its doc comment). A failure here is logged, not fatal.
//   4. If no SenseCAP credentials are saved yet: provisioning_start(),
//      show a "waiting for phone" screen, and wait for its completion
//      callback. Otherwise skip straight to step 5.
//   5. sensecap_client_fetch_device_info() once (feeds the Air Quality
//      tile's/chart's location), then start the dashboard, ui/idle_screen.h's
//      inactivity watcher (must come after the dashboard is loaded — see
//      its own doc comment), and the 5-minute refresh timer. Each
//      refresh also re-fetches every tile's 24h history into
//      net/history_cache.h's background cache — see refresh_task()'s doc
//      comment — so opening a chart never has to fetch anything itself.

#include <string.h>
#include <time.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/timers.h"
#include "freertos/event_groups.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_sntp.h" // esp_sntp_set_sync_interval() — not re-exported by esp_netif_sntp.h
#include "esp_event.h"
#include "nvs_flash.h"
#include "lvgl.h"

#include "storage/credentials_store.h"
#include "storage/unit_preferences_store.h"
#include "storage/theme_store.h"
#include "format/unit_preferences.h"
#include "format/local_time.h"
#include "net/sensecap_client.h"
#include "net/air_quality_client.h"
#include "net/history_cache.h"
#include "net/provisioning.h"
#include "board/display_init.h"
#include "ui/dashboard_tileview.h"
#include "ui/history_chart.h"
#include "ui/idle_screen.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "app_main";

// Interval, in milliseconds, between automatic dashboard refreshes.
// Meaning/range: SenseCAP only refreshes "latest telemetry" every ~5
// minutes — matches the cadence DashboardView.swift's autoRefreshTimer
// and the Apache backend's own cache both use (see root CLAUDE.md's
// "Architecture"). Fixed at 5 * 60 * 1000 = 300000 (5 minutes); not
// user-configurable.
#define REFRESH_INTERVAL_MS (5 * 60 * 1000)

// Capacity, in elements, of refresh_task()'s fixed-size readings array.
// Meaning/range: an upper bound on how many distinct measurement_ids one
// SenseCAP device can report; readings beyond this count are silently
// dropped by sensecap_client_fetch_latest_readings() (matching this
// device's fixed, small-RAM budget) rather than treated as an error. A
// real device reports well under 32 channels in practice.
#define MAX_READINGS 32

// This device's SenseCAP credentials — loaded once at boot (from NVS, or
// via provisioning) and read by every fetch call thereafter. Left
// zero-initialized (all-empty strings) until credentials_store_load() or
// on_provisioning_complete() populates it.
static sensecap_credentials_t s_credentials;
// The dashboard's root screen object (see
// dashboard_tileview_create()'s doc comment — it internally owns the
// swipeable tileview and the floating settings button), or NULL before
// start_dashboard_task() creates it. Only ever passed to lv_scr_load();
// refresh_task() no longer needs to pass this to
// dashboard_tileview_update() directly (that module now tracks its own
// tileview internally — see ui/dashboard_tileview.h).
static lv_obj_t *s_dashboard = NULL;
// Whether the station has a registered SenseCAP position on file — set
// once in start_dashboard_task() from sensecap_client_fetch_device_info(),
// and never changed again for the life of the program (this app doesn't
// re-check for a newly-added position after boot). Gates whether the Air
// Quality tile/fetches happen at all.
static bool s_has_position = false;
// The station's registered latitude, in degrees, valid range [-90, 90];
// only meaningful when s_has_position is true. Set once in
// start_dashboard_task().
// The station's registered longitude, in degrees, valid range
// [-180, 180]; only meaningful when s_has_position is true. Set once in
// start_dashboard_task().
static double s_latitude = 0, s_longitude = 0;

// Temporary bring-up path, NOT the real "no on-device text entry" design
// this app is meant to have — see README.md's "Credential provisioning".
// First-time SoftAP/BLE Wi-Fi provisioning (the `wifi_provisioning`
// component + its examples) is a well-trodden but nontrivial ESP-IDF
// subsystem that deserves being wired in properly rather than guessed at;
// until then, the SSID/password are set via `idf.py menuconfig` ->
// "SenseCAP Weather Indicator Configuration" (see Kconfig.projbuild) and
// baked into this device's own sdkconfig/flash image. Standard ESP-IDF
// station-connect pattern (matches examples/wifi/getting_started/station).
// Bit flag in s_wifi_event_group signaling "Wi-Fi station connected and
// got an IP" — set by wifi_event_handler() on IP_EVENT_STA_GOT_IP.
// FreeRTOS event-group bit 0.
#define WIFI_CONNECTED_BIT BIT0
// Bit flag in s_wifi_event_group signaling "gave up connecting after
// WIFI_MAX_RETRIES retries" — set by wifi_event_handler() once retries
// are exhausted. FreeRTOS event-group bit 1 (distinct from
// WIFI_CONNECTED_BIT so wifi_connect() can wait on either with
// xEventGroupWaitBits() and tell them apart).
#define WIFI_FAIL_BIT BIT1
// Maximum number of automatic reconnect attempts wifi_event_handler()
// makes after a WIFI_EVENT_STA_DISCONNECTED event before giving up and
// setting WIFI_FAIL_BIT. Fixed at 10; not user-configurable. Reset to 0
// (via s_wifi_retry_count) on every successful connection.
#define WIFI_MAX_RETRIES 10

// Signals Wi-Fi connect/fail state between wifi_event_handler() (which
// runs on the system event task) and wifi_connect() (which blocks
// waiting on it). Created fresh in wifi_connect() on every call — this
// app only calls wifi_connect() once at boot, so no cleanup/recreation
// concern arises in practice.
static EventGroupHandle_t s_wifi_event_group;
// Number of consecutive reconnect attempts made since the last
// successful connection. Range: [0, WIFI_MAX_RETRIES]. Reset to 0 on
// every IP_EVENT_STA_GOT_IP; incremented on every
// WIFI_EVENT_STA_DISCONNECTED until it reaches WIFI_MAX_RETRIES, at
// which point wifi_event_handler() stops retrying and sets
// WIFI_FAIL_BIT instead.
static int s_wifi_retry_count = 0;

// esp_event handler for both WIFI_EVENT and IP_EVENT — drives the
// initial connection attempt, automatic reconnect-on-disconnect (up to
// WIFI_MAX_RETRIES times), and signals wifi_connect()'s waiting caller
// via s_wifi_event_group once the outcome (connected or failed) is known.
// arg: opaque context pointer passed through unchanged from
// esp_event_handler_register(); unused (this handler needs no extra
// context beyond the module-level statics above).
// event_base: WIFI_EVENT or IP_EVENT, per this handler's dual
// registration in wifi_connect().
// event_id: the specific event within event_base — this handler only
// acts on WIFI_EVENT_STA_START, WIFI_EVENT_STA_DISCONNECTED, and
// IP_EVENT_STA_GOT_IP; any other id/base combination is silently
// ignored.
// event_data: event-specific payload; only read (as an ip_event_got_ip_t*)
// for IP_EVENT_STA_GOT_IP, where it must not be NULL (esp_event never
// calls this handler with a NULL payload for that event).
// Returns: nothing (void) — matches esp_event_handler_t's signature.
static void wifi_event_handler(void *arg, esp_event_base_t event_base, int32_t event_id, void *event_data)
{
    (void)arg;
    if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_DISCONNECTED) {
        if (s_wifi_retry_count < WIFI_MAX_RETRIES) {
            esp_wifi_connect();
            s_wifi_retry_count++;
            ESP_LOGW(TAG, "Wi-Fi disconnected, retrying (%d/%d)", s_wifi_retry_count, WIFI_MAX_RETRIES);
        } else {
            xEventGroupSetBits(s_wifi_event_group, WIFI_FAIL_BIT);
        }
    } else if (event_base == IP_EVENT && event_id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *event = (ip_event_got_ip_t *)event_data;
        ESP_LOGI(TAG, "Wi-Fi connected, got IP: " IPSTR, IP2STR(&event->ip_info.ip));
        s_wifi_retry_count = 0;
        xEventGroupSetBits(s_wifi_event_group, WIFI_CONNECTED_BIT);
    }
}

// Blocks (up to 20s) until connected or out of retries.
//
// Deliberately does NOT abort the app on a failed *connection* (unlike
// most of this file's ESP_ERROR_CHECK calls) — a missing/wrong Wi-Fi
// config is a day-one setup mistake, not a programmer error, and this
// app has display/UI (and, once real provisioning exists, pairing) that
// should still come up even with no network, the same way the
// dashboard's own refresh_task already tolerates individual fetch
// failures. But esp_netif_init()/esp_event_loop_create_default() (which
// start the underlying TCP/IP task) run unconditionally, before the SSID
// check below, regardless of whether a connection is even attempted —
// skipping them on a missing SSID was this function's original bug:
// every network call elsewhere in this app (mDNS, esp_http_client) still
// runs unconditionally too, and calling any of them against a TCP/IP
// stack that was never started doesn't fail gracefully, it hits
// `assert failed: tcpip_send_msg_wait_sem ... (Invalid mbox)` and reboots
// — reproduced on hardware, not a hypothetical (see indicator/README.md's
// "Fixed after first hardware test").
//
// Takes no arguments (reads the SSID/password from
// CONFIG_SENSECAP_WIFI_SSID/CONFIG_SENSECAP_WIFI_PASSWORD, set via
// `idf.py menuconfig`).
// Returns: ESP_OK if the station connected and got an IP within the 20s
// wait; ESP_ERR_INVALID_STATE if no SSID is configured (TCP/IP stack is
// still brought up in this case — see the log message below for why);
// or ESP_FAIL if a connection attempt was made but didn't succeed (wrong
// password, AP out of range, etc.) within the timeout or
// WIFI_MAX_RETRIES retries. None of these are treated as fatal by the
// caller (app_main()) — see this function's own doc comment above for
// why a failure here doesn't abort the app.
static esp_err_t wifi_connect(void)
{
    s_wifi_event_group = xEventGroupCreate();

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t init_config = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init_config));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL));

    if (strlen(CONFIG_SENSECAP_WIFI_SSID) == 0) {
        ESP_LOGE(TAG, "No Wi-Fi SSID configured — run `idf.py menuconfig`, "
                       "open \"SenseCAP Weather Indicator Configuration\", "
                       "set an SSID/password, then reflash. (Temporary "
                       "bring-up path — see README.md's \"What's stubbed\".) "
                       "TCP/IP stack is up regardless, so network calls "
                       "elsewhere in this app will fail cleanly rather than "
                       "crash — they just won't succeed without an AP to "
                       "reach.");
        return ESP_ERR_INVALID_STATE;
    }

    wifi_config_t wifi_config = {0};
    strncpy((char *)wifi_config.sta.ssid, CONFIG_SENSECAP_WIFI_SSID, sizeof(wifi_config.sta.ssid) - 1);
    strncpy((char *)wifi_config.sta.password, CONFIG_SENSECAP_WIFI_PASSWORD, sizeof(wifi_config.sta.password) - 1);
    wifi_config.sta.threshold.authmode = strlen(CONFIG_SENSECAP_WIFI_PASSWORD) == 0 ? WIFI_AUTH_OPEN : WIFI_AUTH_WPA2_PSK;

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi_config));
    ESP_ERROR_CHECK(esp_wifi_start());

    ESP_LOGI(TAG, "Connecting to Wi-Fi SSID \"%s\"...", CONFIG_SENSECAP_WIFI_SSID);
    EventBits_t bits = xEventGroupWaitBits(s_wifi_event_group, WIFI_CONNECTED_BIT | WIFI_FAIL_BIT,
                                            pdFALSE, pdFALSE, pdMS_TO_TICKS(20000));
    if (bits & WIFI_CONNECTED_BIT) {
        return ESP_OK;
    }
    ESP_LOGE(TAG, "Failed to connect to Wi-Fi SSID \"%s\"", CONFIG_SENSECAP_WIFI_SSID);
    return ESP_FAIL;
}

// How many times to retry a failed fetch within one refresh_task() run,
// and how long to wait between attempts. Exists because the very first
// refresh (fired immediately after start_dashboard_task() creates the
// tileview — see start_refresh()) can land before the network is fully
// settled right after Wi-Fi association, even though the connection
// itself reports connected — reproduced on hardware as
// ESP_ERR_HTTP_CONNECT on that first attempt. Without a retry, that
// single failure left the dashboard permanently empty (no tiles were
// ever added) until the next scheduled refresh 5 minutes later — which
// reads, to someone looking at the screen, as the device having frozen
// on a blank white screen, not as "will recover shortly."
//
// Maximum number of attempts refresh_task() makes to fetch latest
// readings within one refresh cycle before giving up until the next
// scheduled refresh. Fixed at 3; not user-configurable.
#define REFRESH_RETRY_COUNT 3
// Delay, in milliseconds, refresh_task() waits between retry attempts
// (only between attempts, not after the last one). Fixed at 5000 (5
// seconds); not user-configurable.
#define REFRESH_RETRY_DELAY_MS 5000

// Fetches latest readings + Air Quality (if a position is on file) and
// pushes them into the dashboard tileview, then (see the
// history_cache_refresh() call below) re-fetches every one of those
// measurement_ids' 24h history into net/history_cache.h's background
// cache — the same "continuously fetched" cadence as the tiles
// themselves, requested directly: "Change the code so that history data
// is continuously fetched in the same way the tiles update. Tapping on
// a tile should display the latest fetched data without doing a new
// fetch." This app previously fetched a tile's history on demand, only
// when its chart was opened; now every chart's data is always already
// sitting in the cache, so ui/history_chart.c's history_chart_show()
// never blocks on the network at all.
//
// Runs on its own task (network calls block), so the actual LVGL update
// is wrapped in display_lvgl_lock()/unlock() — required for *any* LVGL
// call made outside lvgl_task, not just to guard s_dashboard against
// concurrent mutation (see display_init.h's doc comment on why — this
// app's original boot-crash history is exactly what skipping this looks
// like). The history_cache_refresh() call below touches no LVGL object
// at all (net/history_cache.h's cache is guarded by its own separate
// mutex), so it deliberately runs *outside* the
// display_lvgl_lock()/unlock() pair — there's no reason to hold the UI
// lock for the many-seconds-long sequence of per-measurement HTTP
// fetches that call performs.
// arg: FreeRTOS task pvParameters; unused (this task needs no
// parameters — it reads s_credentials/s_has_position/s_latitude/
// s_longitude/s_dashboard directly).
// Returns: nothing — this is a FreeRTOS task entry point (never returns
// normally; ends by calling vTaskDelete(NULL) on every code path,
// whether the fetch succeeded or exhausted its retries).
static void refresh_task(void *arg)
{
    (void)arg;

    // Fixed-capacity scratch buffer for this refresh's readings — static
    // (not stack-local) purely to avoid putting a
    // MAX_READINGS * sizeof(sensecap_reading_t)-sized array on this
    // task's stack; only ever accessed from within this function, on
    // this task, so there's no cross-task-safety concern despite being
    // static.
    static sensecap_reading_t readings[MAX_READINGS];
    size_t reading_count = 0;
    esp_err_t err = ESP_FAIL;
    for (int attempt = 1; attempt <= REFRESH_RETRY_COUNT; attempt++) {
        err = sensecap_client_fetch_latest_readings(&s_credentials, readings, MAX_READINGS, &reading_count);
        if (err == ESP_OK) {
            break;
        }
        ESP_LOGW(TAG, "refresh: fetch_latest_readings failed (attempt %d/%d): %s",
                 attempt, REFRESH_RETRY_COUNT, esp_err_to_name(err));
        if (attempt < REFRESH_RETRY_COUNT) {
            vTaskDelay(pdMS_TO_TICKS(REFRESH_RETRY_DELAY_MS));
        }
    }
    if (err != ESP_OK) {
        vTaskDelete(NULL);
        return;
    }

    air_quality_reading_t air_quality = {0};
    bool have_air_quality = false;
    if (s_has_position) {
        have_air_quality = air_quality_client_fetch_current(s_latitude, s_longitude, &air_quality) == ESP_OK;
    }

    display_lvgl_lock();
    dashboard_tileview_update(readings, reading_count, &air_quality, have_air_quality);
    display_lvgl_unlock();
    ESP_LOGI(TAG, "refresh: updated %u tile(s)%s", (unsigned)reading_count, have_air_quality ? " + air quality" : "");

    history_cache_refresh(&s_credentials, readings, reading_count, s_has_position, s_latitude, s_longitude);

    vTaskDelete(NULL);
}

// Starts refresh_task() on a new FreeRTOS task, so callers (the boot
// sequence, and refresh_timer_cb() below) never block on the fetch
// itself.
// Takes no arguments.
// Returns: nothing (void) — the refresh's result is applied to the
// dashboard asynchronously by refresh_task() itself; this function only
// starts the task.
static void start_refresh(void)
{
    xTaskCreate(refresh_task, "refresh", 8192, NULL, tskIDLE_PRIORITY + 5, NULL);
}

// FreeRTOS software-timer callback fired every REFRESH_INTERVAL_MS —
// triggers one dashboard refresh.
// timer: the TimerHandle_t that fired; unused (this app only has one
// such timer, so there's nothing to distinguish).
// Returns: nothing (void) — matches TimerCallbackFunction_t's signature.
static void refresh_timer_cb(TimerHandle_t timer)
{
    (void)timer;
    start_refresh();
}

// Does the actual work described on start_dashboard() below — split out
// so start_dashboard() can run it on its own task with an adequately
// large stack (see that function's doc comment for why: this fetches
// over HTTPS, and the default main-task-sized stack it used to run on
// directly is nowhere near big enough for a TLS handshake plus the
// certificate bundle's RSA verification math, which was a real,
// reproduced-on-hardware stack overflow — Guru Meditation Error, unhandled
// debug exception, deep inside mbedtls_ssl_handshake — not a hypothetical
// concern).
// arg: FreeRTOS task pvParameters; unused (this task needs no
// parameters — it reads/writes s_credentials/s_has_position/
// s_latitude/s_longitude/s_dashboard directly).
// Returns: nothing — this is a FreeRTOS task entry point (never returns
// normally; ends by calling vTaskDelete(NULL) once the dashboard is
// created, the first refresh is started, and the recurring refresh timer
// is running).
static void start_dashboard_task(void *arg)
{
    (void)arg;

    sensecap_device_info_t device_info;
    esp_err_t err = sensecap_client_fetch_device_info(&s_credentials, &device_info);
    if (err == ESP_OK && device_info.has_position) {
        s_has_position = true;
        s_latitude = device_info.latitude;
        s_longitude = device_info.longitude;

        // One-off lookup, not re-checked afterward — see
        // format/local_time.h's doc comment for why (this station's
        // physical location, and thus timezone, essentially never
        // changes) and its accepted DST-staleness caveat. A failure here
        // is logged, not fatal — the date/time display just falls back
        // to UTC (local_time_now()'s own default) until the next reboot.
        long utc_offset_seconds = 0;
        if (air_quality_client_fetch_utc_offset_seconds(s_latitude, s_longitude, &utc_offset_seconds) == ESP_OK) {
            local_time_set_utc_offset_seconds(utc_offset_seconds);
            ESP_LOGI(TAG, "local timezone offset: %+ld seconds from UTC", utc_offset_seconds);
        } else {
            ESP_LOGW(TAG, "failed to determine local timezone offset — date/time display will show UTC");
        }
    } else {
        ESP_LOGW(TAG, "no SenseCAP position on file — Air Quality tile will be omitted");
    }

    display_lvgl_lock();
    s_dashboard = dashboard_tileview_create();
    lv_scr_load(s_dashboard);
    // Must come after the dashboard is created and loaded, not before —
    // see idle_screen_init()'s own doc comment for why (it captures
    // lv_scr_act() as "the screen to restore" once the user goes idle,
    // which would be wrong if called any earlier).
    idle_screen_init();
    display_lvgl_unlock();
    ESP_LOGI(TAG, "dashboard started (position on file: %s)", s_has_position ? "yes" : "no");

    start_refresh();

    // Handle to the recurring auto-refresh timer — static (not
    // stack-local) because this function's own task is deleted right
    // after this point (see vTaskDelete(NULL) below), but the timer
    // itself, and FreeRTOS's own internal reference to it, must keep
    // living for the rest of the program; xTimerStart() below doesn't
    // need this variable to persist, but keeping it static (rather than
    // discarding the handle) leaves the door open for a future
    // xTimerStop()/xTimerDelete() without restructuring this function.
    static TimerHandle_t refresh_timer;
    refresh_timer = xTimerCreate("refresh_timer", pdMS_TO_TICKS(REFRESH_INTERVAL_MS), pdTRUE, NULL, refresh_timer_cb);
    xTimerStart(refresh_timer, 0);

    vTaskDelete(NULL);
}

// Called once credentials exist (either already saved, or just received
// via provisioning) — fetches the station's position/name once, wires
// history_chart's context, creates+loads the dashboard, and starts the
// 5-minute refresh cycle. A thin trigger: the real work runs on its own
// task (see start_dashboard_task() above) rather than whichever caller's
// task this function itself runs on (app_main()'s own task at boot, or
// provisioning's httpd task via on_provisioning_complete() below) —
// neither is sized for an HTTPS fetch, and neither is lvgl_task, so the
// LVGL-touching lines need display_lvgl_lock()/unlock() regardless (see
// display_init.h's doc comment on why that part matters too).
// Takes no arguments.
// Returns: nothing (void) — the dashboard is created and populated
// asynchronously by start_dashboard_task(); this function only starts
// that task.
static void start_dashboard(void)
{
    xTaskCreate(start_dashboard_task, "start_dashboard", 8192, NULL, tskIDLE_PRIORITY + 5, NULL);
}

// Interval, in milliseconds, between automatic NTP resyncs — requested
// directly: "resync the time every hour." Fixed at 60 * 60 * 1000 =
// 3600000 (1 hour); not user-configurable. Applied explicitly via
// esp_sntp_set_sync_interval() in sync_time() below rather than left to
// fall out of whatever CONFIG_LWIP_SNTP_UPDATE_DELAY's own Kconfig
// default happens to be (which is *also* 3600000 by default, as it
// happens — but pinning it here makes the 1-hour cadence an explicit,
// visible choice in code instead of an invisible dependency on a
// Kconfig default that could silently change, same reasoning
// sdkconfig.defaults's own doc comments give for pinning other
// Kconfig-derived values explicitly).
#define NTP_RESYNC_INTERVAL_MS (60UL * 60UL * 1000UL)

// Logs every completed NTP sync — both the initial one at boot and every
// automatic resync afterward (see NTP_RESYNC_INTERVAL_MS above).
// Registered as sync_time()'s esp_sntp_config_t.sync_cb, so the SNTP
// module calls this itself on every sync; this file no longer needs its
// own separate "log after the first sync_wait() call" logic; ui/
// dashboard_tileview.c's clock display doesn't depend on this in any
// way (it just reads time(NULL) directly on its own timer) — this
// function exists purely for the serial log's diagnostic value.
// tv: the newly-synced time, as a struct timeval; must not be NULL
// (the SNTP module never calls this with NULL). Only tv->tv_sec is used
// here; tv->tv_usec (sub-second precision) isn't meaningful at this
// log's %H:%M:%S resolution.
// Returns: nothing (void) — matches esp_sntp_time_cb_t's signature.
static void ntp_sync_notification_cb(struct timeval *tv)
{
    time_t now = tv->tv_sec;
    struct tm now_tm;
    localtime_r(&now, &now_tm);
    char now_str[32];
    strftime(now_str, sizeof(now_str), "%Y-%m-%d %H:%M:%S", &now_tm);
    ESP_LOGI(TAG, "NTP time sync complete: %s UTC", now_str);
}

// Syncs the system clock over NTP — must happen after Wi-Fi connects,
// before any code computes a "now" timestamp to send to a server or to
// filter a fetched history series by. Without this, time(NULL) just
// counts seconds since boot (ESP32 has no RTC backed by a real clock
// source until something sets it), so every timestamp derived from it is
// nonsense relative to the real calendar. This was a real,
// reproduced-on-hardware bug, not a hypothetical: with no time sync,
// net/sensecap_client.c's fetch_history() sent list_telemetry_data a
// bogus time_start/time_end window, which SenseCAP correctly rejected
// ("Request parameters are invalid"); net/air_quality_client.c's
// fetch_history() didn't even get a server-side error — it silently
// filtered every real (year-2020s) point out because they all sorted
// after its own bogus "now". See indicator/README.md's "Fixed after
// first hardware test".
//
// Blocks up to 10s waiting for the first sync; a failure here is logged,
// not fatal, same reasoning as a failed Wi-Fi connection — the dashboard
// itself doesn't need real time (only the history chart's fetches, and
// ui/dashboard_tileview.c's clock display, do), so there's no reason to
// hold up the rest of boot over it. Once this first sync succeeds (or
// even if it doesn't — the underlying SNTP client keeps running and
// retrying in the background regardless), the clock keeps itself synced
// automatically every NTP_RESYNC_INTERVAL_MS from here on, with no
// further action needed from this app.
//
// Takes no arguments (always syncs against the fixed "pool.ntp.org"
// server).
// Returns: nothing (void) — success/failure is only logged (via
// ntp_sync_notification_cb() above), not reported to the caller,
// matching the "not fatal" behavior described above.
static void sync_time(void)
{
    esp_sntp_config_t config = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
    config.sync_cb = ntp_sync_notification_cb;
    esp_err_t err = esp_netif_sntp_init(&config);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_netif_sntp_init failed: %s", esp_err_to_name(err));
        return;
    }
    esp_sntp_set_sync_interval(NTP_RESYNC_INTERVAL_MS);

    err = esp_netif_sntp_sync_wait(pdMS_TO_TICKS(10000));
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "NTP time sync did not complete within 10s (%s) — history chart "
                       "fetches will fail until it does; will keep retrying in the background",
                 esp_err_to_name(err));
    }
}

// provisioning.c's completion callback — runs on the HTTP server's task,
// not lvgl_task; safe to call start_dashboard() directly from here now
// that it takes display_lvgl_lock() itself.
// Takes no arguments (matches provisioning_complete_cb_t's signature);
// reads the just-saved credentials back via credentials_store_load()
// rather than receiving them as a parameter, since provisioning.c only
// promises "something was saved," not what.
// Returns: nothing (void). If credentials_store_load() unexpectedly
// fails right after a successful save, logs an error and returns without
// starting the dashboard — this is treated as a should-never-happen
// condition (not retried), since it can only mean an NVS-level failure
// in the same instant a write to that same store just succeeded.
static void on_provisioning_complete(void)
{
    if (credentials_store_load(&s_credentials) != ESP_OK) {
        ESP_LOGE(TAG, "provisioning_complete fired but credentials_store_load failed");
        return;
    }
    provisioning_stop();
    start_dashboard();
}

// ESP-IDF's application entry point — see this file's top doc comment
// for the full boot sequence this function drives.
// Takes no arguments (ESP-IDF's fixed app_main() signature).
// Returns: nothing (void). Per the standard ESP-IDF contract, returning
// from app_main() is not an error — it just ends the startup task; this
// app relies on refresh_timer_cb() and provisioning's HTTP server
// (whichever code path is active) to keep running afterward, as noted at
// the bottom of this function.
void app_main(void)
{
    // SenseCAP/Open-Meteo timestamp parsing (net/http_time.c) goes through
    // mktime() and assumes the process is in UTC.
    setenv("TZ", "UTC0", 1);
    tzset();

    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(credentials_store_init());
    ESP_ERROR_CHECK(unit_preferences_store_init());
    unit_preferences_init(); // loads saved (or default) display units — see ui/settings_screen.h
    ESP_ERROR_CHECK(theme_store_init());

    // Not ESP_ERROR_CHECK'd like the others above — a failure here (PSRAM
    // exhausted) only degrades history charts to permanently empty, it
    // doesn't prevent the rest of the app (Wi-Fi, dashboard tiles,
    // provisioning) from working, so it isn't worth aborting boot over.
    esp_err_t history_cache_err = history_cache_init();
    if (history_cache_err != ESP_OK) {
        ESP_LOGE(TAG, "history_cache_init failed (%s) — history charts will stay empty",
                 esp_err_to_name(history_cache_err));
    }

    ESP_ERROR_CHECK(display_init());

    // Applies the saved (or default, Light) appearance — must come after
    // display_init() (display_set_theme() needs the display driver
    // already registered) and before any screen is created/loaded, so
    // the very first thing the user sees is already in the right theme
    // rather than flashing light-then-dark (or vice versa).
    // display_lvgl_lock()/unlock() wraps this because app_main() runs on
    // its own startup task, not lvgl_task (see display_init.h's doc
    // comment on why every cross-task LVGL touch needs this).
    app_theme_t saved_theme;
    theme_store_load(&saved_theme);
    display_lvgl_lock();
    display_set_theme(saved_theme);
    display_lvgl_unlock();

    esp_err_t wifi_err = wifi_connect();
    if (wifi_err != ESP_OK) {
        ESP_LOGE(TAG, "continuing without Wi-Fi (%s) — network calls below will fail "
                       "until it's configured; see wifi_connect()'s doc comment",
                 esp_err_to_name(wifi_err));
    } else {
        sync_time();
    }

    if (credentials_store_has_credentials()) {
        credentials_store_load(&s_credentials);
        start_dashboard();
    } else {
        ESP_LOGI(TAG, "no saved credentials — starting provisioning (see net/provisioning.h)");
        ESP_ERROR_CHECK(provisioning_start(on_provisioning_complete));
        // TODO: show a "waiting for the SenseCAP Weather app" screen here
        // once display_init() is real, instead of a blank/undefined one.
    }

    // app_main() returning is fine on ESP-IDF (it just ends the startup
    // task) — refresh_timer_cb and provisioning's HTTP server keep the
    // app alive from here.
}
