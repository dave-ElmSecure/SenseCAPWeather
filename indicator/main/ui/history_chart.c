#include "history_chart.h"

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "../net/sensecap_client.h"
#include "../net/air_quality_client.h"
#include "../format/measurement.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "history_chart";
// Sentinel measurement_id string identifying the Air Quality tile/chart,
// which isn't a real SenseCAP measurement_id — must exactly match
// tile.c's own AIR_QUALITY_ID constant. Fixed string, never changes at
// runtime.
static const char *AIR_QUALITY_ID = "air_quality"; // matches tile.c's sentinel

// Maximum number of history points this screen fetches/plots at once.
// Meaning/range: LVGL chart resolution — plenty for a 480px-wide screen
// (each point gets ~5px of width); also caps the size of fetch_result_t's
// fixed-size `points` array, which fetch_task() fills on its own stack-
// sized task before handing the result to the LVGL task. Fixed at 96;
// not user-configurable. A fetch that would return more points than this
// has the excess dropped (see sensecap_client_fetch_history()'s/
// air_quality_client_fetch_history()'s own max_points parameter).
#define MAX_CHART_POINTS 96

// Credentials this file uses for its own sensecap_client_fetch_history()
// calls — a copy set once via history_chart_set_context(), independent
// of whatever app_main.c's s_credentials currently holds (so this file
// doesn't need a direct dependency on app_main.c's internals).
static sensecap_credentials_t s_creds;
// Whether the station has a registered SenseCAP position on file — set
// via history_chart_set_context(); when false, opening the Air Quality
// chart fails fast with ESP_ERR_NOT_FOUND instead of attempting a
// request with no coordinates.
static bool s_has_position = false;
// The station's registered latitude, in degrees, valid range [-90, 90];
// only meaningful when s_has_position is true. Set via
// history_chart_set_context().
// The station's registered longitude, in degrees, valid range
// [-180, 180]; only meaningful when s_has_position is true. Set via
// history_chart_set_context().
static double s_latitude = 0, s_longitude = 0;

// The currently-shown full-screen chart object, or NULL when no chart
// screen is currently displayed/being built. Created in
// history_chart_show(), deleted (asynchronously) in back_btn_cb().
static lv_obj_t *s_screen = NULL;
// The screen that was active before history_chart_show() was called
// (the dashboard tileview) — back_btn_cb() reloads this on Back. NULL
// only if history_chart_show() was somehow called with no screen active,
// which doesn't happen in this app's normal flow.
static lv_obj_t *s_previous_screen = NULL;
// The lv_chart widget on the current chart screen, or NULL when no chart
// screen exists. apply_result_cb() writes fetched points into this.
static lv_obj_t *s_chart = NULL;
// The single data series plotted on s_chart, or NULL when no chart
// screen exists.
static lv_chart_series_t *s_series = NULL;
// The header label showing the current chart's title (a measurement
// label, or "Air Quality"), or NULL when no chart screen exists.
static lv_obj_t *s_title_label = NULL;

// The measurement_id (or AIR_QUALITY_ID) the currently-shown/most-recently-
// requested chart is for — set at the top of history_chart_show(), at
// most SENSECAP_MEASUREMENT_ID_MAX - 1 characters plus the NUL (longer
// ids are truncated by the strncpy() call that sets it). Currently
// write-only in practice (nothing reads it back), kept for future
// features that might need to know "which chart is open" without
// threading the id through separately.
static char s_current_measurement_id[SENSECAP_MEASUREMENT_ID_MAX];

// Parameters handed from start_fetch() to fetch_task() across the task
// boundary — heap-allocated (via lv_mem_alloc()) since the two run on
// different tasks and the caller (start_fetch()) returns before the
// fetch completes.
typedef struct {
    // The measurement_id (or AIR_QUALITY_ID) to fetch history for; at
    // most SENSECAP_MEASUREMENT_ID_MAX - 1 characters plus the NUL.
    char measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
} fetch_request_t;

// Result handed from fetch_task() to apply_result_cb() across the task
// boundary (via lv_async_call()) — heap-allocated (via lv_mem_alloc())
// for the same reason as fetch_request_t above; freed by
// apply_result_cb() once applied to the chart.
typedef struct {
    // Up to MAX_CHART_POINTS history points, ascending by time. Only the
    // first `count` entries are meaningful; the rest are unused/
    // zero-initialized.
    sensecap_history_point_t points[MAX_CHART_POINTS];
    // Number of valid entries in `points`, in range [0, MAX_CHART_POINTS].
    // 0 means the fetch failed or returned no data — not distinguished
    // further at this layer (see fetch_task()'s doc comment).
    size_t count;
} fetch_result_t;

// See history_chart.h for this function's full argument contract.
void history_chart_set_context(const sensecap_credentials_t *creds, bool has_position, double latitude, double longitude)
{
    s_creds = *creds;
    s_has_position = has_position;
    s_latitude = latitude;
    s_longitude = longitude;
}

// Runs on the LVGL task (marshaled via lv_async_call from fetch_task) —
// safe to touch s_chart/s_series here.
//
// Raw SenseCAP/Open-Meteo values span wildly different magnitudes
// depending on measurement — Barometric Pressure is in pascals (~100,000)
// and AQI runs 0-500, while LVGL's chart defaults to a 0-100 Y-range and
// `lv_coord_t` is a 16-bit type by default (max ~32767) — casting a raw
// pascal value straight into it doesn't just render off-scale, it
// overflows the storage itself. Rather than special-case every
// measurement's known unit range, every dataset here is normalized into
// a fixed 0-1000 display range based on its own min/max, which works for
// any measurement without per-type knowledge (the tradeoff, acceptable
// for this screen's scope: no real Y-axis unit labels, same
// no-per-user-unit-selection simplification format/unit_conversion.h's
// doc comment already notes for tiles).
//
// user_data: the fetch_result_t* produced by fetch_task() and passed
// through lv_async_call(); must not be NULL (fetch_task() always passes
// a valid heap-allocated result). Ownership transfers to this function,
// which frees it (via lv_mem_free()) before returning — callers must not
// touch it afterward.
// Returns: nothing (void) — matches lv_async_call()'s callback signature.
static void apply_result_cb(void *user_data)
{
    fetch_result_t *result = (fetch_result_t *)user_data;

    lv_chart_set_point_count(s_chart, result->count > 0 ? result->count : 1);
    lv_chart_set_all_value(s_chart, s_series, LV_CHART_POINT_NONE);

    if (result->count > 0) {
        double min_value = result->points[0].value;
        double max_value = result->points[0].value;
        for (size_t i = 1; i < result->count; i++) {
            if (result->points[i].value < min_value) min_value = result->points[i].value;
            if (result->points[i].value > max_value) max_value = result->points[i].value;
        }
        if (max_value <= min_value) {
            // All points equal (or only one point) — pad symmetrically so
            // the range below isn't degenerate (zero-width).
            min_value -= 1;
            max_value += 1;
        }

        const lv_coord_t display_min = 0;
        const lv_coord_t display_max = 1000;
        lv_chart_set_range(s_chart, LV_CHART_AXIS_PRIMARY_Y, display_min, display_max);

        for (size_t i = 0; i < result->count; i++) {
            double normalized = (result->points[i].value - min_value) / (max_value - min_value);
            lv_coord_t scaled = (lv_coord_t)(display_min + normalized * (display_max - display_min));
            lv_chart_set_next_value(s_chart, s_series, scaled);
        }
        ESP_LOGI(TAG, "chart: %u point(s) plotted, raw value range [%.2f, %.2f]",
                 (unsigned)result->count, min_value, max_value);
    } else {
        ESP_LOGW(TAG, "chart: fetch returned 0 points");
    }

    lv_chart_refresh(s_chart);
    lv_mem_free(result);
}

// Runs on its own FreeRTOS task since esp_http_client_perform() blocks —
// must never touch LVGL objects directly (see history_chart.h's doc
// comment on lv_async_call).
//
// arg: the fetch_request_t* allocated by start_fetch() (passed as the
// FreeRTOS task's pvParameters); must not be NULL. Ownership transfers
// to this function, which frees it before the task deletes itself.
// Returns: nothing — this is a FreeRTOS task entry point (never returns
// normally; ends by calling vTaskDelete(NULL)). Its result reaches the
// caller asynchronously via lv_async_call(apply_result_cb, ...), not via
// a return value.
static void fetch_task(void *arg)
{
    fetch_request_t *req = (fetch_request_t *)arg;

    fetch_result_t *result = lv_mem_alloc(sizeof(fetch_result_t));
    memset(result, 0, sizeof(*result));

    esp_err_t err;
    if (strcmp(req->measurement_id, AIR_QUALITY_ID) == 0) {
        if (s_has_position) {
            err = air_quality_client_fetch_history(s_latitude, s_longitude,
                                                     result->points, MAX_CHART_POINTS, &result->count);
        } else {
            err = ESP_ERR_NOT_FOUND;
        }
    } else {
        err = sensecap_client_fetch_history(&s_creds, req->measurement_id,
                                             result->points, MAX_CHART_POINTS, &result->count);
    }

    if (err != ESP_OK) {
        ESP_LOGW(TAG, "history fetch for %s failed: %s", req->measurement_id, esp_err_to_name(err));
        result->count = 0;
    }

    lv_async_call(apply_result_cb, result);
    lv_mem_free(req);
    vTaskDelete(NULL);
}

// Kicks off an asynchronous history fetch for `measurement_id` on a new
// FreeRTOS task, so the caller (the LVGL task, via history_chart_show())
// never blocks on the network request itself.
// measurement_id: NUL-terminated measurement_id string (or
// AIR_QUALITY_ID) to fetch history for; must not be NULL. Copied into a
// heap-allocated fetch_request_t (truncated to
// SENSECAP_MEASUREMENT_ID_MAX - 1 characters if longer), so the caller's
// buffer need not outlive this call.
// Returns: nothing (void) — the fetch's eventual result reaches
// apply_result_cb() asynchronously; this function only starts the task.
static void start_fetch(const char *measurement_id)
{
    fetch_request_t *req = lv_mem_alloc(sizeof(fetch_request_t));
    strncpy(req->measurement_id, measurement_id, sizeof(req->measurement_id) - 1);
    // Stack size chosen generously for esp_http_client + TLS + cJSON's
    // recursive parse — matches this project's other network-fetch tasks.
    xTaskCreate(fetch_task, "history_fetch", 8192, req, tskIDLE_PRIORITY + 5, NULL);
}

// LV_EVENT_CLICKED handler for the chart screen's "Back" button — returns
// to the dashboard and deletes the chart screen.
// e: the LVGL click event; unused (this handler doesn't need any details
// from it beyond the fact that a click happened).
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void back_btn_cb(lv_event_t *e)
{
    (void)e;
    if (s_previous_screen != NULL) {
        lv_scr_load(s_previous_screen);
    }
    lv_obj_t *to_delete = s_screen;
    s_screen = NULL;
    lv_obj_del_async(to_delete); // deferred: the screen we're deleting may still be mid-event-dispatch
}

// See history_chart.h for this function's full argument contract and
// behavior overview.
void history_chart_show(const char *measurement_id)
{
    strncpy(s_current_measurement_id, measurement_id, sizeof(s_current_measurement_id) - 1);
    s_previous_screen = lv_scr_act();

    s_screen = lv_obj_create(NULL);
    lv_obj_set_flex_flow(s_screen, LV_FLEX_FLOW_COLUMN);

    lv_obj_t *header = lv_obj_create(s_screen);
    lv_obj_set_size(header, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(header, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(header, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);

    lv_obj_t *back_btn = lv_btn_create(header);
    lv_obj_add_event_cb(back_btn, back_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_label_set_text(lv_label_create(back_btn), LV_SYMBOL_LEFT " Back");

    bool is_air_quality = strcmp(measurement_id, AIR_QUALITY_ID) == 0;
    s_title_label = lv_label_create(header);
    lv_label_set_text(s_title_label, is_air_quality ? "Air Quality" : measurement_info_for(measurement_id)->label);

    s_chart = lv_chart_create(s_screen);
    lv_obj_set_size(s_chart, lv_pct(95), lv_pct(65));
    lv_chart_set_type(s_chart, LV_CHART_TYPE_LINE);
    lv_chart_set_update_mode(s_chart, LV_CHART_UPDATE_MODE_CIRCULAR);
    s_series = lv_chart_add_series(s_chart, lv_palette_main(LV_PALETTE_BLUE), LV_CHART_AXIS_PRIMARY_Y);

    lv_scr_load(s_screen);
    start_fetch(measurement_id);
}
