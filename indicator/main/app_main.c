// Entry point — mirrors the boot-time role WeatherStationApp.swift and
// DashboardView.swift's .task together play on iOS: load/obtain
// credentials, then poll SenseCAP (and Open-Meteo, for the Air Quality
// tile) on a fixed cadence and keep the dashboard's tiles current.
//
// Boot sequence:
//   1. nvs_flash_init() + credentials_store_init()
//   2. display_init() — runs before Wi-Fi deliberately: this app has
//      nothing else that can put anything on screen, so if step 3 below
//      fails/hangs, the display should already be up rather than staying
//      dark with no way to tell why (see the "beeps once, blank screen"
//      failure this ordering fixes — display_init() never ran because
//      the previous ordering's wifi_connect() stub aborted the whole app
//      first via ESP_ERROR_CHECK).
//   3. Wi-Fi station mode connect (see wifi_connect() below — a
//      menuconfig-set-SSID bring-up stand-in, not real pairing yet; see
//      its doc comment). A failure here is logged, not fatal.
//   4. If no SenseCAP credentials are saved yet: provisioning_start(),
//      show a "waiting for phone" screen, and wait for its completion
//      callback. Otherwise skip straight to step 5.
//   5. sensecap_client_fetch_device_info() once (feeds the Air Quality
//      tile's location and history_chart's Air Quality fetches — see
//      history_chart_set_context()), then start the dashboard and the
//      5-minute refresh timer.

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
#include "esp_event.h"
#include "nvs_flash.h"
#include "lvgl.h"

#include "storage/credentials_store.h"
#include "net/sensecap_client.h"
#include "net/air_quality_client.h"
#include "net/provisioning.h"
#include "board/display_init.h"
#include "ui/dashboard_tileview.h"
#include "ui/history_chart.h"

static const char *TAG = "app_main";

// SenseCAP only refreshes "latest telemetry" every ~5 minutes — matches
// the cadence DashboardView.swift's autoRefreshTimer and the Apache
// backend's own cache both use (see root CLAUDE.md's "Architecture").
#define REFRESH_INTERVAL_MS (5 * 60 * 1000)

#define MAX_READINGS 32

static sensecap_credentials_t s_credentials;
static lv_obj_t *s_dashboard = NULL;
static bool s_has_position = false;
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
#define WIFI_CONNECTED_BIT BIT0
#define WIFI_FAIL_BIT BIT1
#define WIFI_MAX_RETRIES 10

static EventGroupHandle_t s_wifi_event_group;
static int s_wifi_retry_count = 0;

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
#define REFRESH_RETRY_COUNT 3
#define REFRESH_RETRY_DELAY_MS 5000

// Fetches latest readings + Air Quality (if a position is on file) and
// pushes them into the dashboard tileview. Runs on its own task (network
// calls block), so the actual LVGL update is wrapped in
// display_lvgl_lock()/unlock() — required for *any* LVGL call made
// outside lvgl_task, not just to guard s_dashboard against concurrent
// mutation (see display_init.h's doc comment on why — this app's
// original boot-crash history is exactly what skipping this looks like).
static void refresh_task(void *arg)
{
    (void)arg;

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
    dashboard_tileview_update(s_dashboard, readings, reading_count, &air_quality, have_air_quality);
    display_lvgl_unlock();
    ESP_LOGI(TAG, "refresh: updated %u tile(s)%s", (unsigned)reading_count, have_air_quality ? " + air quality" : "");
    vTaskDelete(NULL);
}

static void start_refresh(void)
{
    xTaskCreate(refresh_task, "refresh", 8192, NULL, tskIDLE_PRIORITY + 5, NULL);
}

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
static void start_dashboard_task(void *arg)
{
    (void)arg;

    sensecap_device_info_t device_info;
    esp_err_t err = sensecap_client_fetch_device_info(&s_credentials, &device_info);
    if (err == ESP_OK && device_info.has_position) {
        s_has_position = true;
        s_latitude = device_info.latitude;
        s_longitude = device_info.longitude;
    } else {
        ESP_LOGW(TAG, "no SenseCAP position on file — Air Quality tile will be omitted");
    }
    history_chart_set_context(&s_credentials, s_has_position, s_latitude, s_longitude);

    display_lvgl_lock();
    s_dashboard = dashboard_tileview_create();
    lv_scr_load(s_dashboard);
    display_lvgl_unlock();
    ESP_LOGI(TAG, "dashboard started (position on file: %s)", s_has_position ? "yes" : "no");

    start_refresh();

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
static void start_dashboard(void)
{
    xTaskCreate(start_dashboard_task, "start_dashboard", 8192, NULL, tskIDLE_PRIORITY + 5, NULL);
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
// itself doesn't need real time (only the history chart's fetches do),
// so there's no reason to hold up the rest of boot over it.
static void sync_time(void)
{
    esp_sntp_config_t config = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
    esp_err_t err = esp_netif_sntp_init(&config);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_netif_sntp_init failed: %s", esp_err_to_name(err));
        return;
    }

    err = esp_netif_sntp_sync_wait(pdMS_TO_TICKS(10000));
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "NTP time sync did not complete within 10s (%s) — history chart "
                       "fetches will fail until it does; will keep retrying in the background",
                 esp_err_to_name(err));
        return;
    }

    time_t now = time(NULL);
    struct tm now_tm;
    localtime_r(&now, &now_tm);
    char now_str[32];
    strftime(now_str, sizeof(now_str), "%Y-%m-%d %H:%M:%S", &now_tm);
    ESP_LOGI(TAG, "NTP time sync complete: %s UTC", now_str);
}

// provisioning.c's completion callback — runs on the HTTP server's task,
// not lvgl_task; safe to call start_dashboard() directly from here now
// that it takes display_lvgl_lock() itself.
static void on_provisioning_complete(void)
{
    if (credentials_store_load(&s_credentials) != ESP_OK) {
        ESP_LOGE(TAG, "provisioning_complete fired but credentials_store_load failed");
        return;
    }
    provisioning_stop();
    start_dashboard();
}

void app_main(void)
{
    // SenseCAP/Open-Meteo timestamp parsing (net/http_time.c) goes through
    // mktime() and assumes the process is in UTC.
    setenv("TZ", "UTC0", 1);
    tzset();

    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(credentials_store_init());
    ESP_ERROR_CHECK(display_init());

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
