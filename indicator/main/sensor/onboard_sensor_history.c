#include "onboard_sensor_history.h"

#include <string.h>
#include <time.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "onboard_sensor.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "onboard_sensor_history";

// Index into s_series[] for each of the four onboard readings this
// module tracks. Private to this file — not the same enum as
// ui/tile.h's onboard_sensor_kind_t (this file intentionally has no
// dependency on ui/ — see onboard_sensor_history.h's doc comment on
// layering); just happens to track the same four readings, for the
// same reason.
enum {
    SERIES_CO2 = 0,
    SERIES_TVOC,
    SERIES_TEMP,
    SERIES_HUMIDITY,
    SERIES_COUNT,
};

// Sentinel measurement_id string for each series index above — must
// exactly match ui/tile.c's own ONBOARD_SENSOR_IDS array (duplicated
// rather than shared — see this file's header doc comment).
static const char *SERIES_IDS[SERIES_COUNT] = {
    [SERIES_CO2] = "indoor_co2",
    [SERIES_TVOC] = "indoor_tvoc",
    [SERIES_TEMP] = "indoor_temp",
    [SERIES_HUMIDITY] = "indoor_humidity",
};

// One reading's rolling 24h series — a fixed-capacity, always-
// chronological array (see append_point()'s doc comment for why a
// simple shift-on-overflow beats a circular buffer here).
typedef struct {
    sensecap_history_point_t points[ONBOARD_HISTORY_MAX_POINTS];
    // Number of valid entries in `points`, in range
    // [0, ONBOARD_HISTORY_MAX_POINTS]. Only points[0..count-1] are
    // meaningful.
    size_t count;
} onboard_history_series_t;

// This module's four rolling series — PSRAM-allocated (see
// onboard_sensor_history_init()'s doc comment for why), SERIES_COUNT
// elements, indexed by the SERIES_* enum above. NULL until
// onboard_sensor_history_init() succeeds, and for the rest of the
// program if that allocation failed.
static onboard_history_series_t *s_series = NULL;

// Guards every read/write of s_series — onboard_sensor_history_sample()
// (the writer, called from app_main.c's timer-service-task-driven
// refresh_timer_cb()) and onboard_sensor_history_get() (the reader,
// called from the LVGL task via ui/history_chart.c) run on different
// FreeRTOS tasks, so without this a reader could observe a series
// mid-update. NULL until onboard_sensor_history_init() creates it.
static SemaphoreHandle_t s_mutex;

// Appends one point to `series`, evicting the oldest point first if it's
// already at capacity. Caller must hold s_mutex.
//
// Uses a plain shift-then-append rather than a circular (wraparound)
// buffer — an O(ONBOARD_HISTORY_MAX_POINTS) memmove() on every call once
// full, which sounds worse than it is: this only runs once per sample
// (every 5 minutes — see onboard_sensor_history_sample()'s doc comment),
// so a few hundred 16-byte struct copies is computationally irrelevant.
// In exchange, `points[0..count-1]` is always simple, contiguous,
// already-chronological — no wraparound bookkeeping for
// onboard_sensor_history_get()'s reader (or this file's own future
// maintainer) to get wrong. Matches this app's established preference
// for simplicity over micro-optimization elsewhere (see e.g.
// ui/dashboard_tileview.c's insertion sort over a faster but more
// complex alternative).
// series: the series to append to; must not be NULL.
// now: the new point's timestamp, seconds since epoch (UTC) — any
// value, typically time(NULL) at the moment of sampling.
// value: the new point's value; any finite double.
// Returns: nothing (void).
static void append_point(onboard_history_series_t *series, time_t now, double value)
{
    sensecap_history_point_t new_point = {.time = now, .value = value};
    if (series->count < ONBOARD_HISTORY_MAX_POINTS) {
        series->points[series->count++] = new_point;
    } else {
        memmove(&series->points[0], &series->points[1], (ONBOARD_HISTORY_MAX_POINTS - 1) * sizeof(new_point));
        series->points[ONBOARD_HISTORY_MAX_POINTS - 1] = new_point;
    }
}

// See onboard_sensor_history.h for this function's full argument/
// return-value contract.
esp_err_t onboard_sensor_history_init(void)
{
    s_mutex = xSemaphoreCreateMutex();
    if (s_mutex == NULL) {
        ESP_LOGE(TAG, "failed to create history mutex");
        return ESP_ERR_NO_MEM;
    }

    size_t bytes = SERIES_COUNT * sizeof(onboard_history_series_t);
    s_series = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM);
    if (s_series == NULL) {
        ESP_LOGE(TAG, "failed to allocate %u-byte PSRAM onboard sensor history", (unsigned)bytes);
        return ESP_ERR_NO_MEM;
    }
    memset(s_series, 0, bytes);
    return ESP_OK;
}

// See onboard_sensor_history.h for this function's full argument/
// return-value contract.
void onboard_sensor_history_sample(void)
{
    if (s_series == NULL) {
        return; // init never ran, or failed — nothing to sample into
    }

    onboard_sensor_data_t data;
    onboard_sensor_get(&data);
    time_t now = time(NULL);

    xSemaphoreTake(s_mutex, portMAX_DELAY);
    if (data.co2_valid) {
        append_point(&s_series[SERIES_CO2], now, data.co2_ppm);
    }
    if (data.tvoc_valid) {
        append_point(&s_series[SERIES_TVOC], now, data.tvoc_index);
    }
    if (data.temp_valid) {
        append_point(&s_series[SERIES_TEMP], now, data.temp_c);
    }
    if (data.humidity_valid) {
        append_point(&s_series[SERIES_HUMIDITY], now, data.humidity_pct);
    }
    xSemaphoreGive(s_mutex);

    ESP_LOGI(TAG, "sampled onboard sensor history (co2=%u tvoc=%u temp=%u humidity=%u point(s) so far)",
             (unsigned)s_series[SERIES_CO2].count, (unsigned)s_series[SERIES_TVOC].count,
             (unsigned)s_series[SERIES_TEMP].count, (unsigned)s_series[SERIES_HUMIDITY].count);
}

// See onboard_sensor_history.h for this function's full argument/
// return-value contract.
bool onboard_sensor_history_get(const char *measurement_id, sensecap_history_point_t *out_points, size_t max_points,
                                 size_t *out_count)
{
    *out_count = 0;

    int index = -1;
    for (int i = 0; i < SERIES_COUNT; i++) {
        if (strcmp(SERIES_IDS[i], measurement_id) == 0) {
            index = i;
            break;
        }
    }
    if (index < 0) {
        return false;
    }
    if (s_series == NULL) {
        return true; // matched one of the four ids, but init never succeeded
    }

    xSemaphoreTake(s_mutex, portMAX_DELAY);
    onboard_history_series_t *series = &s_series[index];
    size_t count = series->count;
    size_t start = 0;
    if (count > max_points) {
        start = count - max_points; // keep only the most recent max_points
        count = max_points;
    }
    memcpy(out_points, &series->points[start], count * sizeof(sensecap_history_point_t));
    xSemaphoreGive(s_mutex);

    *out_count = count;
    return true;
}

// See onboard_sensor_history.h for this function's full argument/return-
// value contract.
bool onboard_sensor_history_get_range(const char *measurement_id, double *out_min, double *out_max)
{
    int index = -1;
    for (int i = 0; i < SERIES_COUNT; i++) {
        if (strcmp(SERIES_IDS[i], measurement_id) == 0) {
            index = i;
            break;
        }
    }
    if (index < 0 || s_series == NULL) {
        return false;
    }
    bool found = false;
    xSemaphoreTake(s_mutex, portMAX_DELAY);
    const onboard_history_series_t *series = &s_series[index];
    if (series->count > 0) {
        double low = series->points[0].value;
        double high = series->points[0].value;
        for (size_t i = 1; i < series->count; i++) {
            if (series->points[i].value < low) low = series->points[i].value;
            if (series->points[i].value > high) high = series->points[i].value;
        }
        *out_min = low;
        *out_max = high;
        found = true;
    }
    xSemaphoreGive(s_mutex);
    return found;
}
