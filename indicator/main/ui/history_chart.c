#include "history_chart.h"

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "../net/sensecap_client.h"
#include "../net/air_quality_client.h"
#include "../format/measurement.h"

static const char *TAG = "history_chart";
static const char *AIR_QUALITY_ID = "air_quality"; // matches tile.c's sentinel

// LVGL chart resolution — plenty for a 480px-wide screen; also caps the
// stack-friendly fixed-size buffer fetch_task() fills before handing
// results to the LVGL task.
#define MAX_CHART_POINTS 96

static sensecap_credentials_t s_creds;
static bool s_has_position = false;
static double s_latitude = 0, s_longitude = 0;

static lv_obj_t *s_screen = NULL;
static lv_obj_t *s_previous_screen = NULL;
static lv_obj_t *s_chart = NULL;
static lv_chart_series_t *s_series = NULL;
static lv_obj_t *s_title_label = NULL;

static char s_current_measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
static sensecap_history_range_t s_current_range = SENSECAP_HISTORY_RANGE_24H;

typedef struct {
    char measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
    sensecap_history_range_t range;
} fetch_request_t;

typedef struct {
    sensecap_history_point_t points[MAX_CHART_POINTS];
    size_t count;
} fetch_result_t;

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
static void fetch_task(void *arg)
{
    fetch_request_t *req = (fetch_request_t *)arg;

    fetch_result_t *result = lv_mem_alloc(sizeof(fetch_result_t));
    memset(result, 0, sizeof(*result));

    esp_err_t err;
    if (strcmp(req->measurement_id, AIR_QUALITY_ID) == 0) {
        if (s_has_position) {
            err = air_quality_client_fetch_history(s_latitude, s_longitude, req->range,
                                                     result->points, MAX_CHART_POINTS, &result->count);
        } else {
            err = ESP_ERR_NOT_FOUND;
        }
    } else {
        err = sensecap_client_fetch_history(&s_creds, req->measurement_id, req->range,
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

static void start_fetch(const char *measurement_id, sensecap_history_range_t range)
{
    fetch_request_t *req = lv_mem_alloc(sizeof(fetch_request_t));
    strncpy(req->measurement_id, measurement_id, sizeof(req->measurement_id) - 1);
    req->range = range;
    // Stack size chosen generously for esp_http_client + TLS + cJSON's
    // recursive parse — matches this project's other network-fetch tasks.
    xTaskCreate(fetch_task, "history_fetch", 8192, req, tskIDLE_PRIORITY + 5, NULL);
}

static void range_btn_cb(lv_event_t *e)
{
    sensecap_history_range_t range = (sensecap_history_range_t)(intptr_t)lv_event_get_user_data(e);
    s_current_range = range;
    start_fetch(s_current_measurement_id, range);
}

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

static void add_range_button(lv_obj_t *parent, const char *label, sensecap_history_range_t range)
{
    lv_obj_t *btn = lv_btn_create(parent);
    lv_obj_add_event_cb(btn, range_btn_cb, LV_EVENT_CLICKED, (void *)(intptr_t)range);
    lv_obj_t *btn_label = lv_label_create(btn);
    lv_label_set_text(btn_label, label);
}

void history_chart_show(const char *measurement_id)
{
    strncpy(s_current_measurement_id, measurement_id, sizeof(s_current_measurement_id) - 1);
    s_current_range = SENSECAP_HISTORY_RANGE_24H;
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

    lv_obj_t *range_row = lv_obj_create(s_screen);
    lv_obj_set_size(range_row, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(range_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(range_row, LV_FLEX_ALIGN_SPACE_EVENLY, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    add_range_button(range_row, "24h", SENSECAP_HISTORY_RANGE_24H);
    add_range_button(range_row, "7d", SENSECAP_HISTORY_RANGE_7D);
    add_range_button(range_row, "30d", SENSECAP_HISTORY_RANGE_30D);

    lv_scr_load(s_screen);
    start_fetch(measurement_id, s_current_range);
}
