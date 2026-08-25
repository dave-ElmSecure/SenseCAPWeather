#include "history_cache.h"

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "air_quality_client.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "history_cache";

// Sentinel measurement_id key this cache stores the Air Quality entry
// under — must exactly match ui/tile.c's and ui/history_chart.c's own
// AIR_QUALITY_ID constant. Fixed string, never changes at runtime.
static const char *AIR_QUALITY_ID = "air_quality";

// One cached measurement's history — a fixed-size slot in s_entries.
typedef struct {
    // The measurement_id (or AIR_QUALITY_ID) this slot holds history
    // for, or an empty string if this slot is unused. At most
    // SENSECAP_MEASUREMENT_ID_MAX - 1 characters plus the NUL.
    char measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
    // Up to HISTORY_CACHE_MAX_POINTS history points, ascending by time.
    // Only the first `count` entries are meaningful.
    sensecap_history_point_t points[HISTORY_CACHE_MAX_POINTS];
    // Number of valid entries in `points`, in range
    // [0, HISTORY_CACHE_MAX_POINTS].
    size_t count;
    // True once this slot has been fetched successfully at least once
    // (distinguishes "fetched, but SenseCAP had 0 points to report" from
    // "never fetched yet" — both leave `count` at 0).
    bool valid;
} history_cache_entry_t;

// The cache's backing storage — a HISTORY_CACHE_CAPACITY-element array
// allocated once from PSRAM by history_cache_init() (see its doc
// comment for why PSRAM, not a `static` array). NULL until then, and
// for the rest of the program if that allocation failed.
static history_cache_entry_t *s_entries = NULL;

// Guards every read/write of s_entries — history_cache_refresh() (the
// writer, on its own background task) and history_cache_get() (the
// reader, called from the LVGL task via ui/history_chart.c) run on
// different FreeRTOS tasks, so without this a reader could observe a
// slot mid-update (e.g. `count` already updated but `points` not yet
// fully copied). NULL until history_cache_init() creates it.
static SemaphoreHandle_t s_mutex;

// See history_cache.h for this function's full argument/return-value
// contract.
esp_err_t history_cache_init(void)
{
    s_mutex = xSemaphoreCreateMutex();
    if (s_mutex == NULL) {
        ESP_LOGE(TAG, "failed to create cache mutex");
        return ESP_ERR_NO_MEM;
    }

    size_t bytes = HISTORY_CACHE_CAPACITY * sizeof(history_cache_entry_t);
    s_entries = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM);
    if (s_entries == NULL) {
        ESP_LOGE(TAG, "failed to allocate %u-byte PSRAM history cache", (unsigned)bytes);
        return ESP_ERR_NO_MEM;
    }
    memset(s_entries, 0, bytes);
    return ESP_OK;
}

// Finds the cache slot for `measurement_id`, allocating a new (empty,
// invalid) one from the first unused entry in s_entries if it isn't
// already present. Caller must hold s_mutex.
// measurement_id: NUL-terminated key to find/create a slot for; must not
// be NULL. Truncated to SENSECAP_MEASUREMENT_ID_MAX - 1 characters if
// longer, same as elsewhere in this app, when a new slot is created for
// it.
// Returns: a pointer into s_entries for this measurement_id's slot, or
// NULL if it isn't already cached AND every slot is already in use for a
// different id (HISTORY_CACHE_CAPACITY exceeded) — the caller logs this
// case, not this function.
static history_cache_entry_t *find_or_create_slot(const char *measurement_id)
{
    history_cache_entry_t *first_empty = NULL;
    for (int i = 0; i < HISTORY_CACHE_CAPACITY; i++) {
        if (s_entries[i].measurement_id[0] != '\0' && strcmp(s_entries[i].measurement_id, measurement_id) == 0) {
            return &s_entries[i];
        }
        if (first_empty == NULL && s_entries[i].measurement_id[0] == '\0') {
            first_empty = &s_entries[i];
        }
    }
    if (first_empty != NULL) {
        strncpy(first_empty->measurement_id, measurement_id, SENSECAP_MEASUREMENT_ID_MAX - 1);
    }
    return first_empty;
}

// Fetches history for one measurement_id and, on success, stores it
// into that measurement_id's cache slot (creating one if needed).
// measurement_id: NUL-terminated key to fetch/cache; must not be NULL.
// creds: pointer to this device's saved SenseCAP credentials; must not
// be NULL. Passed through unchanged to sensecap_client_fetch_history().
// Returns: nothing (void). Logs and leaves the slot's previous value in
// place on any failure (fetch error, or cache full) — see
// history_cache_refresh()'s own doc comment for the reasoning.
static void refresh_one(const char *measurement_id, const sensecap_credentials_t *creds)
{
    sensecap_history_point_t points[HISTORY_CACHE_MAX_POINTS];
    size_t count = 0;
    esp_err_t err = sensecap_client_fetch_history(creds, measurement_id, points, HISTORY_CACHE_MAX_POINTS, &count);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "history_cache_refresh: fetch for %s failed: %s", measurement_id, esp_err_to_name(err));
        return;
    }

    xSemaphoreTake(s_mutex, portMAX_DELAY);
    history_cache_entry_t *slot = find_or_create_slot(measurement_id);
    if (slot != NULL) {
        memcpy(slot->points, points, count * sizeof(sensecap_history_point_t));
        slot->count = count;
        slot->valid = true;
    } else {
        ESP_LOGW(TAG, "history_cache_refresh: cache full, dropping %s", measurement_id);
    }
    xSemaphoreGive(s_mutex);
}

// See history_cache.h for this function's full argument/return-value
// contract.
void history_cache_refresh(const sensecap_credentials_t *creds, const sensecap_reading_t *readings,
                            size_t reading_count, bool has_position, double latitude, double longitude)
{
    if (s_entries == NULL) {
        ESP_LOGW(TAG, "history_cache_refresh: cache unavailable (allocation failed at boot)");
        return;
    }

    for (size_t i = 0; i < reading_count; i++) {
        refresh_one(readings[i].measurement_id, creds);
    }

    if (has_position) {
        sensecap_history_point_t points[HISTORY_CACHE_MAX_POINTS];
        size_t count = 0;
        esp_err_t err =
            air_quality_client_fetch_history(latitude, longitude, points, HISTORY_CACHE_MAX_POINTS, &count);
        if (err != ESP_OK) {
            ESP_LOGW(TAG, "history_cache_refresh: air quality fetch failed: %s", esp_err_to_name(err));
        } else {
            xSemaphoreTake(s_mutex, portMAX_DELAY);
            history_cache_entry_t *slot = find_or_create_slot(AIR_QUALITY_ID);
            if (slot != NULL) {
                memcpy(slot->points, points, count * sizeof(sensecap_history_point_t));
                slot->count = count;
                slot->valid = true;
            } else {
                ESP_LOGW(TAG, "history_cache_refresh: cache full, dropping air quality");
            }
            xSemaphoreGive(s_mutex);
        }
    }

    ESP_LOGI(TAG, "history_cache_refresh: updated history for %u measurement(s)%s", (unsigned)reading_count,
             has_position ? " + air quality" : "");
}

// See history_cache.h for this function's full argument/return-value
// contract.
bool history_cache_get(const char *measurement_id, sensecap_history_point_t *out_points, size_t max_points,
                        size_t *out_count)
{
    *out_count = 0;
    if (s_entries == NULL) {
        return false;
    }

    bool found = false;
    xSemaphoreTake(s_mutex, portMAX_DELAY);
    for (int i = 0; i < HISTORY_CACHE_CAPACITY; i++) {
        if (s_entries[i].valid && strcmp(s_entries[i].measurement_id, measurement_id) == 0) {
            size_t copy_count = s_entries[i].count < max_points ? s_entries[i].count : max_points;
            memcpy(out_points, s_entries[i].points, copy_count * sizeof(sensecap_history_point_t));
            *out_count = copy_count;
            found = true;
            break;
        }
    }
    xSemaphoreGive(s_mutex);
    return found;
}
