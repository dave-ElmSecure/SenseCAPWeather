// Entry point — mirrors the boot-time role WeatherStationApp.swift and
// DashboardView.swift's .task together play on iOS: load/obtain
// credentials, then poll SenseCAP (and Open-Meteo, for the Air Quality
// tile) on a fixed cadence and keep the dashboard's tiles current.
//
// Boot sequence:
//   1. nvs_flash_init() + credentials_store_init()
//   2. Wi-Fi station mode connect (see wifi_connect() below — NOT
//      implemented here; see its doc comment)
//   3. display_init() — also NOT implemented here; see board/display_init.h
//   4. If no SenseCAP credentials are saved yet: provisioning_start(),
//      show a "waiting for phone" screen, and wait for its completion
//      callback. Otherwise skip straight to step 5.
//   5. sensecap_client_fetch_device_info() once (feeds the Air Quality
//      tile's location and history_chart's Air Quality fetches — see
//      history_chart_set_context()), then start the dashboard and the
//      5-minute refresh timer.

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/timers.h"
#include "esp_log.h"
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

// NOT implemented here — see README.md's "Credential provisioning" and
// board/display_init.h's doc comment for the same reasoning: Wi-Fi
// station provisioning (first-time SoftAP/BLE setup, or just connecting
// with previously-saved AP credentials on subsequent boots) is a
// well-trodden but nontrivial ESP-IDF subsystem (the `wifi_provisioning`
// component + its examples) that deserves being wired in against real
// hardware rather than guessed at here. Must block until an IP address is
// obtained before returning.
static esp_err_t wifi_connect(void)
{
    ESP_LOGE(TAG, "wifi_connect() is a stub — see this function's doc comment");
    return ESP_ERR_NOT_SUPPORTED;
}

// Fetches latest readings + Air Quality (if a position is on file) and
// pushes them into the dashboard tileview. Runs on its own task (network
// calls block) and only touches LVGL objects via dashboard_tileview_update,
// which callers must ensure is safe to call from here — v1 calls it
// directly for simplicity, which is only sound because nothing else
// mutates s_dashboard concurrently (no gesture handler deletes/recreates
// it) — a stricter version would marshal through lv_async_call the same
// way ui/history_chart.c does for its own fetches.
static void refresh_task(void *arg)
{
    (void)arg;

    static sensecap_reading_t readings[MAX_READINGS];
    size_t reading_count = 0;
    esp_err_t err = sensecap_client_fetch_latest_readings(&s_credentials, readings, MAX_READINGS, &reading_count);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "refresh: fetch_latest_readings failed: %s", esp_err_to_name(err));
        vTaskDelete(NULL);
        return;
    }

    air_quality_reading_t air_quality = {0};
    bool have_air_quality = false;
    if (s_has_position) {
        have_air_quality = air_quality_client_fetch_current(s_latitude, s_longitude, &air_quality) == ESP_OK;
    }

    dashboard_tileview_update(s_dashboard, readings, reading_count, &air_quality, have_air_quality);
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

// Called once credentials exist (either already saved, or just received
// via provisioning) — fetches the station's position/name once, wires
// history_chart's context, creates+loads the dashboard, and starts the
// 5-minute refresh cycle.
static void start_dashboard(void)
{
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

    s_dashboard = dashboard_tileview_create();
    lv_scr_load(s_dashboard);

    start_refresh();

    static TimerHandle_t refresh_timer;
    refresh_timer = xTimerCreate("refresh_timer", pdMS_TO_TICKS(REFRESH_INTERVAL_MS), pdTRUE, NULL, refresh_timer_cb);
    xTimerStart(refresh_timer, 0);
}

// provisioning.c's completion callback — runs on the HTTP server's task,
// not the LVGL task, so it only loads credentials into s_credentials and
// hands off; the actual UI transition happens back on... (see note below)
static void on_provisioning_complete(void)
{
    if (credentials_store_load(&s_credentials) != ESP_OK) {
        ESP_LOGE(TAG, "provisioning_complete fired but credentials_store_load failed");
        return;
    }
    provisioning_stop();
    // NOTE: start_dashboard() creates/loads LVGL objects and must run on
    // the LVGL task, not this callback's (esp_http_server request) task —
    // wire this through lv_async_call(start_dashboard_cb, NULL) once
    // display_init()/the LVGL task loop exist; left as a direct call here
    // since neither does yet (see board/display_init.h).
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

    ESP_ERROR_CHECK(wifi_connect());
    ESP_ERROR_CHECK(display_init());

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
