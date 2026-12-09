// Entry point — mirrors the boot-time role SenseCAP_WeatherApp.swift and
// DashboardView.swift's .task together play on iOS: load/obtain
// credentials, then poll SenseCAP (and Open-Meteo, for the Air Quality
// tile) on a fixed cadence and keep the dashboard's tiles current.
//
// Boot sequence:
//   1. nvs_flash_init() + credentials_store_init() +
//      unit_preferences_store_init()/unit_preferences_init() +
//      theme_store_init() + screen_timeout_store_init() +
//      history_cache_init()
//   2. display_init() — runs before Wi-Fi deliberately: this app has
//      nothing else that can put anything on screen, so if step 3 below
//      fails/hangs, the display should already be up rather than staying
//      dark with no way to tell why (see the "beeps once, blank screen"
//      failure this ordering fixes — display_init() never ran because
//      an earlier ordering's Wi-Fi bring-up aborted the whole app first
//      via ESP_ERROR_CHECK). display_set_theme() with the saved (or
//      default) appearance runs right after, so the first thing shown is
//      already in the right theme. onboard_sensor_init() (see
//      sensor/onboard_sensor.h) runs right after — independent of
//      Wi-Fi/SenseCAP entirely, so it starts as early as boot allows,
//      giving the onboard CO2/TVOC/temperature/humidity tiles (see
//      ui/dashboard_tileview.c) the most time to have real data by the
//      time the dashboard first appears.
//   3. wifi_init_common() — brings up the TCP/IP stack, the default
//      event loop, and the Wi-Fi driver itself (STA mode), unconditionally
//      and regardless of what happens next; no actual connection is
//      attempted yet.
//   4. provisioning_is_complete() decides which of two paths this boot
//      takes:
//      - Already provisioned (real Wi-Fi STA credentials AND SenseCAP
//        credentials both already stored): esp_wifi_start() connects
//        using those stored credentials directly, wait_for_wifi_connection()
//        blocks briefly for the result, then step 5 below runs.
//      - Not yet provisioned: ui/provisioning_choice_screen.h shows two
//        buttons — "Pair with Phone" (net/provisioning.h's BLE-based
//        flow) or "Enter Manually" (ui/manual_entry_screen.h's on-screen
//        form) — requested directly: "implement three mechanisms and
//        ask the user which to choose" (narrowed to these two; a third,
//        SD-card-based option was ruled out — see net/provisioning.h's
//        doc comment for why). Either mechanism's completion callback
//        re-enters this same step 4 decision (on_ble_provisioning_complete()/
//        on_manual_entry_complete() both lead to step 5 once both
//        credential sets are confirmed present).
//   5. sensecap_client_fetch_device_info() once (feeds the Air Quality
//      tile's/chart's location and format/local_time.h's timezone
//      lookup), then start the dashboard, ui/idle_screen.h's inactivity
//      watcher (must come after the dashboard is loaded — see its own
//      doc comment), and the 5-minute refresh timer. Each refresh also
//      re-fetches every tile's 24h history into net/history_cache.h's
//      background cache — see refresh_task()'s doc comment — so opening
//      a chart never has to fetch anything itself. The same timer also
//      samples sensor/onboard_sensor_history.h's local rolling 24h
//      history for the four onboard-sensor tiles (no fetch involved —
//      see that module's doc comment for why it shares this timer
//      anyway), first seeded immediately in step 5 itself rather than
//      waiting for the timer's first tick.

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
#include "storage/screen_timeout_store.h"
#include "storage/tile_order_store.h"
#include "storage/brightness_store.h"
#include "format/unit_preferences.h"
#include "format/local_time.h"
#include "format/rain_accumulation.h"
#include "net/sensecap_client.h"
#include "net/air_quality_client.h"
#include "net/history_cache.h"
#include "net/provisioning.h"
#include "board/display_init.h"
#include "board/backlight.h"
#include "sensor/onboard_sensor.h"
#include "sensor/onboard_sensor_history.h"
#include "ui/dashboard_tileview.h"
#include "ui/history_chart.h"
#include "ui/idle_screen.h"
#include "ui/night_dim.h"
#include "ui/provisioning_choice_screen.h"
#include "ui/manual_entry_screen.h"
#include "ui/station_cards.h"
#include "storage/records_store.h"
#include "format/local_time.h"
#include "storage/language_store.h"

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
// one of this file's provisioning-completion callbacks populates it.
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

// Bit flag in s_wifi_event_group signaling "Wi-Fi station connected and
// got an IP" — set by wifi_event_handler() on IP_EVENT_STA_GOT_IP.
// FreeRTOS event-group bit 0.
#define WIFI_CONNECTED_BIT BIT0
// Bit flag in s_wifi_event_group signaling "gave up connecting after
// WIFI_MAX_RETRIES retries" — set by wifi_event_handler() once retries
// are exhausted. FreeRTOS event-group bit 1 (distinct from
// WIFI_CONNECTED_BIT so wait_for_wifi_connection() can wait on either
// with xEventGroupWaitBits() and tell them apart).
#define WIFI_FAIL_BIT BIT1
// Maximum number of automatic reconnect attempts wifi_event_handler()
// makes after a WIFI_EVENT_STA_DISCONNECTED event before giving up and
// setting WIFI_FAIL_BIT. Fixed at 10; not user-configurable. Reset to 0
// (via s_wifi_retry_count) on every successful connection.
#define WIFI_MAX_RETRIES 10

// Signals Wi-Fi connect/fail state between wifi_event_handler() (which
// runs on the system event task) and wait_for_wifi_connection() (which
// blocks waiting on it). Created once in wifi_init_common() — this app
// only calls that once at boot, so no cleanup/recreation concern arises
// in practice.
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
// WIFI_MAX_RETRIES times), and signals wait_for_wifi_connection()'s
// waiting caller via s_wifi_event_group once the outcome (connected or
// failed) is known. Also the same handler `wifi_provisioning`'s own BLE
// flow relies on to actually connect once it applies received
// credentials (esp_wifi_start() there fires WIFI_EVENT_STA_START exactly
// as it would here) — this app only ever needs one WIFI_EVENT/IP_EVENT
// handler regardless of which provisioning path was taken.
// arg: opaque context pointer passed through unchanged from
// esp_event_handler_register(); unused (this handler needs no extra
// context beyond the module-level statics above).
// event_base: WIFI_EVENT or IP_EVENT, per this handler's dual
// registration in wifi_init_common().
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

// Brings up the TCP/IP stack, the default event loop, and the Wi-Fi
// driver itself (STA mode) — unconditionally, regardless of whether this
// device is already provisioned or is about to show
// ui/provisioning_choice_screen.h instead. No actual connection attempt
// happens here; that's each boot path's own job (see
// wait_for_wifi_connection() for the "already provisioned" path, and
// net/provisioning.h/ui/manual_entry_screen.h for the other two).
//
// Must run unconditionally, every boot, before anything else touches the
// network: mDNS/esp_http_client/wifi_provisioning calls against a TCP/IP
// stack that was never started don't fail gracefully, they hit
// `assert failed: tcpip_send_msg_wait_sem ... (Invalid mbox)` and reboot
// — reproduced on hardware, not a hypothetical, back when this
// function's predecessor (wifi_connect()) used to skip this step
// whenever no SSID was configured (see indicator/README.md's "Fixed
// after first hardware test").
//
// Takes no arguments.
// Returns: nothing (void) — every step here is wrapped in
// ESP_ERROR_CHECK(), since none of them have a meaningful degraded mode
// to fall back to (unlike an actual failed *connection*, which is
// handled separately and non-fatally by each boot path).
static void wifi_init_common(void)
{
    s_wifi_event_group = xEventGroupCreate();

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t init_config = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init_config));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
}

// Blocks (up to 20s) until Wi-Fi reports connected or gives up — shared
// by the "already provisioned" boot path and ui/manual_entry_screen.h's
// completion path (both call esp_wifi_start() themselves, using
// already-stored or just-entered credentials, and need to wait for the
// result the same way). The BLE provisioning path doesn't need this:
// `wifi_provisioning`'s own WIFI_PROV_END event only fires after Wi-Fi
// has already connected successfully — see net/provisioning.c.
//
// Deliberately does not treat a timeout/failure as fatal — a wrong
// password or an out-of-range AP is a day-one setup mistake, not a
// programmer error, and this app's dashboard/UI should still come up
// (with fetches failing individually and retrying, the same way
// refresh_task() already tolerates them) rather than the whole app
// aborting over it.
//
// Takes no arguments (reads s_wifi_event_group, populated once by
// wifi_init_common()).
// Returns: nothing (void) — a timeout is only logged.
static void wait_for_wifi_connection(void)
{
    EventBits_t bits = xEventGroupWaitBits(s_wifi_event_group, WIFI_CONNECTED_BIT | WIFI_FAIL_BIT, pdFALSE, pdFALSE,
                                            pdMS_TO_TICKS(20000));
    if (bits & WIFI_CONNECTED_BIT) {
        return;
    }
    ESP_LOGE(TAG, "Wi-Fi did not connect within 20s — network calls will fail until it does");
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

// Maximum raw Rain Accumulation history points
// substitute_rain_rolling_total() fetches to compute the tile's figure
// from. Meaning/range: 288 is 24 hours at SenseCAP's ~5-minute reporting
// cadence — the same cap net/sensecap_client.c's own HISTORY_LIMIT
// applies to a 24-hour fetch, so this never truncates a response that
// call would return in full. Fixed; not user-configurable.
#define RAIN_HISTORY_MAX_POINTS 288

// Replaces the Rain Accumulation reading's raw value with a rolling
// 24-hour total, in place, before the tiles are drawn — or drops the
// reading entirely if that can't be computed this cycle.
//
// SenseCAP reports "4213" as a running total *since the station was last
// reset* (weeks or months, potentially), which says less and less about
// "how much has it actually rained" the longer the station runs. Every
// other platform target substitutes a computed rolling 24-hour total for
// it before display (see format/rain_accumulation.h, and e.g.
// ios/SenseCAP_Weather/Networking/SenseCAPClient.swift's
// fetchLatestReadings()); this is that same substitution, and it is what
// makes the tile agree with the trailing-total history chart behind it
// (net/history_cache.c) — both are "rain in the last 24 hours".
//
// Costs one extra list_telemetry_data request per refresh cycle, on the
// same background task as the readings fetch itself. On failure the
// reading is removed from the array rather than left showing SenseCAP's
// misleading raw figure — the same degrade-by-omission choice the other
// platforms make (the tile simply doesn't appear that cycle).
//
// readings: the refresh's readings array, modified in place; must not be
// NULL if *reading_count > 0.
// reading_count: in/out — the number of valid entries in `readings`,
// decremented by one if the Rain Accumulation reading is dropped; must
// not be NULL.
// Returns: nothing (void). A missing "4213" reading (this station doesn't
// report rain) is a no-op, not an error.
static void substitute_rain_rolling_total(sensecap_reading_t *readings, size_t *reading_count)
{
    size_t index = *reading_count;
    for (size_t i = 0; i < *reading_count; i++) {
        if (strcmp(readings[i].measurement_id, RAIN_ACCUMULATION_MEASUREMENT_ID) == 0) {
            index = i;
            break;
        }
    }
    if (index == *reading_count) {
        return;
    }

    // static (not stack-local) for the same reason `readings` itself is —
    // see refresh_task()'s comment; only ever touched on that one task.
    static sensecap_history_point_t history[RAIN_HISTORY_MAX_POINTS];
    size_t count = 0;
    esp_err_t err =
        sensecap_client_fetch_history(&s_credentials, RAIN_ACCUMULATION_MEASUREMENT_ID, history,
                                      RAIN_HISTORY_MAX_POINTS, &count, 0);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "refresh: rain history fetch failed (%s), omitting the rain tile this cycle",
                 esp_err_to_name(err));
        memmove(&readings[index], &readings[index + 1],
                (*reading_count - index - 1) * sizeof(sensecap_reading_t));
        (*reading_count)--;
        return;
    }
    readings[index].value = rain_rolling_total(history, count);
}

// Snapshots everything the station cards (ui/station_cards.h) draw from:
// the position, the latest temperature/humidity/wind, the 24-hour
// temperature range and wind readings from net/history_cache.h, and the
// records from storage/records_store.h. Runs on the refresh task, after
// history_cache_refresh(), and touches no LVGL object.
// readings/reading_count: this cycle's readings (count may be 0).
// out: filled in; must not be NULL.
// Returns: nothing (void).
static void build_station_cards(const sensecap_reading_t *readings, size_t reading_count, station_cards_data_t *out)
{
    memset(out, 0, sizeof(*out));
    out->has_position = s_has_position;
    out->latitude = s_latitude;
    out->longitude = s_longitude;
    out->utc_offset_s = local_time_utc_offset_seconds();
    for (size_t i = 0; i < reading_count; i++) {
        const sensecap_reading_t *r = &readings[i];
        if (strcmp(r->measurement_id, "4097") == 0) { out->has_air = true; out->air_c = r->value; }
        else if (strcmp(r->measurement_id, "4098") == 0) { out->has_humidity = true; out->humidity = r->value; }
        else if (strcmp(r->measurement_id, "4105") == 0) { out->has_wind = true; out->wind_mps = r->value; }
    }
    out->has_temp_range = history_cache_get_range("4097", &out->temp_min_c, &out->temp_max_c);
    records_store_compute(out->utc_offset_s, &out->records);
    // static: 2 × 300 points × 16 bytes is too much for this task's stack.
    static sensecap_history_point_t directions[HISTORY_CACHE_MAX_POINTS], speeds[HISTORY_CACHE_MAX_POINTS];
    size_t direction_count = 0, speed_count = 0;
    if (history_cache_get("4104", directions, HISTORY_CACHE_MAX_POINTS, &direction_count)
        && history_cache_get("4105", speeds, HISTORY_CACHE_MAX_POINTS, &speed_count)) {
        wind_rose_from_series(directions, direction_count, speeds, speed_count, &out->rose);
    } else {
        wind_rose_init(&out->rose);
    }
}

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

    // Before anything is drawn: "4213" arrives as a since-last-reset
    // running total, which isn't what this app displays for it.
    substitute_rain_rolling_total(readings, &reading_count);

    // The station's own health (online/battery) for the dashboard's warning
    // banner — optional: on failure the banner just keeps the last status
    // (the "no new readings" check needs only the readings).
    sensecap_station_status_t station_status;
    bool have_station_status = sensecap_client_fetch_station_status(&s_credentials, &station_status) == ESP_OK;

    display_lvgl_lock();
    dashboard_tileview_update(readings, reading_count, &air_quality, have_air_quality);
    if (have_station_status) {
        dashboard_tileview_set_station_status(&station_status);
    }
    display_lvgl_unlock();
    ESP_LOGI(TAG, "refresh: updated %u tile(s)%s", (unsigned)reading_count, have_air_quality ? " + air quality" : "");

    history_cache_refresh(&s_credentials, readings, reading_count, s_has_position, s_latitude, s_longitude);

    // One missing past day per cycle into the Records store (three
    // requests), then the station cards from the now-fresh history.
    records_store_backfill_one(&s_credentials, local_time_utc_offset_seconds());
    static station_cards_data_t cards;
    build_station_cards(readings, reading_count, &cards);

    // The tiles were rebuilt above from the *previous* cycle's history;
    // now that it's fresh, bring their 24-hour low/high lines up to date.
    display_lvgl_lock();
    dashboard_tileview_set_cards(&cards);
    dashboard_tileview_refresh_extremes();
    display_lvgl_unlock();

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
// triggers one dashboard refresh, and (see
// onboard_sensor_history_sample()'s own doc comment for why this shares
// the same timer rather than running its own) one onboard-sensor-history
// sample. Runs on the timer service task, not lvgl_task — safe to call
// onboard_sensor_history_sample() directly here with no
// display_lvgl_lock()/unlock(), since it touches no LVGL object, only
// sensor/onboard_sensor_history.h's own separately-mutex-guarded
// storage.
// timer: the TimerHandle_t that fired; unused (this app only has one
// such timer, so there's nothing to distinguish).
// Returns: nothing (void) — matches TimerCallbackFunction_t's signature.
static void refresh_timer_cb(TimerHandle_t timer)
{
    (void)timer;
    start_refresh();
    onboard_sensor_history_sample();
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
    // Seeds the first onboard-sensor-history point immediately, rather
    // than leaving every onboard-sensor chart empty for a full
    // REFRESH_INTERVAL_MS until refresh_timer_cb()'s first tick — mirrors
    // start_refresh()'s own "kick off the first fetch now, not on a
    // delay" role for the SenseCAP-driven tiles/charts, immediately
    // above.
    onboard_sensor_history_sample();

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
// via one of the two provisioning mechanisms) — fetches the station's
// position/name once, creates+loads the dashboard, and starts the
// 5-minute refresh cycle. A thin trigger: the real work runs on its own
// task (see start_dashboard_task() above) rather than whichever caller's
// task this function itself runs on (app_main()'s own task at boot, or
// net/provisioning.c's event-handler task, or lvgl_task via
// ui/manual_entry_screen.h's Submit button) — none of those are sized
// for an HTTPS fetch, and none is lvgl_task, so the LVGL-touching lines
// need display_lvgl_lock()/unlock() regardless (see display_init.h's doc
// comment on why that part matters too).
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

// Forward declaration — show_provisioning_choice() and the two
// on_*_chosen() callbacks below call each other (each mechanism's
// failure-to-fully-complete path re-shows the choice screen).
static void show_provisioning_choice(void);

// net/provisioning.h's completion callback for the BLE pairing path —
// runs from inside `wifi_provisioning`'s own event handling (not
// lvgl_task), once WIFI_PROV_END fires (Wi-Fi has already connected
// successfully at this point — see provisioning.c's prov_event_handler()).
// Takes no arguments (matches provisioning_complete_cb_t's signature).
// Returns: nothing (void). If SenseCAP credentials are still missing at
// this point (the phone app sent Wi-Fi credentials without first sending
// SenseCAP credentials to the custom endpoint — see
// provisioning_start_ble()'s doc comment on why ordering matters), logs
// an error and re-shows the provisioning choice screen rather than
// starting a dashboard with no way to fetch anything; otherwise loads
// the credentials and starts the dashboard.
static void on_ble_provisioning_complete(void)
{
    if (!credentials_store_has_credentials()) {
        ESP_LOGE(TAG, "BLE provisioning finished but SenseCAP credentials are still missing "
                       "(phone app must send them before completing Wi-Fi setup) — showing setup screen again");
        display_lvgl_lock();
        show_provisioning_choice();
        display_lvgl_unlock();
        return;
    }
    credentials_store_load(&s_credentials);
    sync_time();
    start_dashboard();
}

// ui/manual_entry_screen.h's completion callback — runs on lvgl_task
// (the Submit button's own LV_EVENT_CLICKED handler), once Wi-Fi
// credentials have been applied (esp_wifi_start() already called by
// manual_entry_screen.c itself) and SenseCAP credentials saved.
// Takes no arguments (matches manual_entry_complete_cb_t's signature).
// Returns: nothing (void). Blocks (via wait_for_wifi_connection(), up to
// 20s) waiting for the just-applied Wi-Fi credentials to actually
// connect — safe to block here since this runs on lvgl_task only in the
// sense that LVGL's own button-click dispatch called it directly, not
// from inside lv_timer_handler()'s normal per-tick budget; a 20s block
// here does delay this device's UI from responding to anything else for
// that long, an accepted trade-off given manual entry is already a
// multi-step, unhurried flow.
static void on_manual_entry_complete(void)
{
    credentials_store_load(&s_credentials);
    wait_for_wifi_connection();
    sync_time();
    start_dashboard();
}

// ui/provisioning_choice_screen.h's "Pair with Phone" callback — starts
// BLE provisioning.
// Takes no arguments (matches provisioning_choice_pair_cb_t's signature).
// Returns: nothing (void). If provisioning_start_ble() itself fails to
// even start (e.g. BLE stack init failure), logs an error and re-shows
// the choice screen rather than leaving the device on a screen that
// silently does nothing.
static void on_pair_chosen(void)
{
    if (provisioning_start_ble(on_ble_provisioning_complete) != ESP_OK) {
        ESP_LOGE(TAG, "failed to start BLE provisioning — showing setup screen again");
        show_provisioning_choice();
    }
}

// ui/provisioning_choice_screen.h's "Enter Manually" callback — shows
// the on-screen credential entry form.
// Takes no arguments (matches provisioning_choice_manual_cb_t's
// signature).
// Returns: nothing (void).
static void on_manual_entry_chosen(void)
{
    manual_entry_screen_show(on_manual_entry_complete, show_provisioning_choice);
}

// Shows ui/provisioning_choice_screen.h, wired to this file's own
// on_pair_chosen()/on_manual_entry_chosen() callbacks — the one place
// this file creates that screen, so every caller (app_main() at boot,
// and this file's own provisioning-failure fallback paths) shows it
// configured identically.
// Takes no arguments.
// Returns: nothing (void).
static void show_provisioning_choice(void)
{
    provisioning_choice_screen_show(on_pair_chosen, on_manual_entry_chosen);
}

// ESP-IDF's application entry point — see this file's top doc comment
// for the full boot sequence this function drives.
// Takes no arguments (ESP-IDF's fixed app_main() signature).
// Returns: nothing (void). Per the standard ESP-IDF contract, returning
// from app_main() is not an error — it just ends the startup task; this
// app relies on refresh_timer_cb() and (until provisioning finishes,
// whichever mechanism the user picks) LVGL's own event dispatch to keep
// running afterward, as noted at the bottom of this function.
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
    ESP_ERROR_CHECK(screen_timeout_store_init());
    ESP_ERROR_CHECK(tile_order_store_init()); // saved dashboard tile order — see ui/tile_order_screen.h
    ESP_ERROR_CHECK(brightness_store_init()); // Brightness / Night Dimming — see ui/night_dim.h
    // Records card's per-day summaries — non-fatal: on an NVS error the
    // store just starts empty (see storage/records_store.h).
    records_store_init();
    // UI language: the paired phone's, saved at pairing (see
    // storage/language_store.h); English until a phone has sent one. Set
    // before any screen is built, since screens translate their text as
    // they're created.
    i18n_lang_t saved_language;
    language_store_load(&saved_language);
    i18n_set_language(saved_language);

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

    // Takes the backlight pin over for PWM (board/backlight.h) and applies
    // the saved brightness right away, so a dimmed setting doesn't flash
    // full brightness through onboarding/boot. Not ESP_ERROR_CHECK'd: on
    // failure the backlight just stays at the BSP's full-on level.
    if (backlight_init() == ESP_OK) {
        display_lvgl_lock();
        night_dim_init();
        display_lvgl_unlock();
    }

    // Starts the RP2040 UART link (see sensor/onboard_sensor.h) as early
    // as possible — deliberately before wifi_init_common() below, since
    // this link has nothing to do with Wi-Fi/SenseCAP at all, and the
    // sooner it starts, the sooner the onboard CO2/TVOC/temperature/
    // humidity tiles have real data by the time the dashboard first
    // appears (see ui/dashboard_tileview.c's rebuild_tiles(), which
    // seeds those tiles from whatever's already been received). Not
    // ESP_ERROR_CHECK'd, same reasoning as history_cache_init() above —
    // a failure here (e.g. UART driver install failure) only degrades
    // the four onboard-sensor tiles to a permanent "no data yet"
    // placeholder; it doesn't prevent the rest of the app (Wi-Fi,
    // SenseCAP-driven tiles, provisioning) from working.
    esp_err_t onboard_sensor_err = onboard_sensor_init();
    if (onboard_sensor_err != ESP_OK) {
        ESP_LOGE(TAG, "onboard_sensor_init failed (%s) — onboard sensor tiles will stay empty",
                 esp_err_to_name(onboard_sensor_err));
    }

    // Allocates sensor/onboard_sensor_history.h's rolling-24h-history
    // storage — not ESP_ERROR_CHECK'd, same non-fatal reasoning as
    // history_cache_init()/onboard_sensor_init() above: a failure here
    // (PSRAM exhausted) only means the four onboard-sensor tiles' charts
    // stay permanently empty, not that the tiles themselves (or anything
    // else in the app) stop working.
    esp_err_t onboard_sensor_history_err = onboard_sensor_history_init();
    if (onboard_sensor_history_err != ESP_OK) {
        ESP_LOGE(TAG, "onboard_sensor_history_init failed (%s) — onboard sensor history charts will stay empty",
                 esp_err_to_name(onboard_sensor_history_err));
    }

    wifi_init_common();

    if (provisioning_is_complete()) {
        ESP_LOGI(TAG, "already provisioned — connecting to Wi-Fi");
        credentials_store_load(&s_credentials);
        ESP_ERROR_CHECK(esp_wifi_start());
        wait_for_wifi_connection();
        sync_time();
        start_dashboard();
    } else {
        ESP_LOGI(TAG, "not yet provisioned — showing setup screen (see net/provisioning.h)");
        display_lvgl_lock();
        show_provisioning_choice();
        display_lvgl_unlock();
    }

    // app_main() returning is fine on ESP-IDF (it just ends the startup
    // task) — refresh_timer_cb, LVGL's own event dispatch, and (if BLE
    // pairing was chosen) `wifi_provisioning`'s own event handling all
    // keep the app alive from here.
}
