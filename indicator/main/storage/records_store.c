#include "records_store.h"

#include <string.h>
#include <time.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "net/history_cache.h"
#include "nvs.h"

// Log tag for this module.
static const char *TAG = "records_store";

// NVS namespace for the records (one of several app namespaces in the
// shared "nvs" partition).
static const char *NVS_NAMESPACE = "sensecap_rec";
// NVS key of the day_record_t array blob.
static const char *KEY_DAYS = "days";
// NVS key of the device EUI the stored days belong to.
static const char *KEY_EUI = "eui";

// Readings fetched per measurement for one day: 288 is 24 h at
// SenseCAP's ~5-minute cadence, plus slack for a 25-hour DST day.
#define DAY_POINTS_MAX 320

// The stored days, unordered. Only touched on the refresh task (and once
// at boot, before it starts).
static day_record_t s_days[RECORDS_STORE_CAPACITY];
// Valid entries in s_days.
static size_t s_count = 0;
// Device EUI s_days belongs to ("" when none).
static char s_eui[CREDS_DEVICE_EUI_MAX_LEN] = "";

// See records_store.h for this function's full contract.
esp_err_t records_store_init(void)
{
    s_count = 0;
    s_eui[0] = '\0';
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle);
    if (err != ESP_OK) {
        return err == ESP_ERR_NVS_NOT_FOUND ? ESP_OK : err; // first boot
    }
    size_t size = sizeof(s_days);
    err = nvs_get_blob(handle, KEY_DAYS, s_days, &size);
    if (err == ESP_OK && size % sizeof(day_record_t) == 0) {
        s_count = size / sizeof(day_record_t);
        size_t eui_len = sizeof(s_eui);
        if (nvs_get_str(handle, KEY_EUI, s_eui, &eui_len) != ESP_OK) s_eui[0] = '\0';
    } else {
        s_count = 0;
    }
    nvs_close(handle);
    ESP_LOGI(TAG, "loaded %u stored day(s)", (unsigned)s_count);
    return ESP_OK;
}

// Writes s_days and s_eui to NVS.
// Takes no arguments. Returns: ESP_OK or the NVS error (logged).
static esp_err_t persist(void)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open failed: %s", esp_err_to_name(err));
        return err;
    }
    err = nvs_set_blob(handle, KEY_DAYS, s_days, s_count * sizeof(day_record_t));
    if (err == ESP_OK) err = nvs_set_str(handle, KEY_EUI, s_eui);
    if (err == ESP_OK) err = nvs_commit(handle);
    nvs_close(handle);
    if (err != ESP_OK) ESP_LOGE(TAG, "saving records failed: %s", esp_err_to_name(err));
    return err;
}

// Whether a local day is stored. day: local day number.
static bool is_stored(int32_t day)
{
    for (size_t i = 0; i < s_count; i++) {
        if (s_days[i].day == day) return true;
    }
    return false;
}

// Adds a day, dropping the oldest when full. record: must not be NULL.
static void store_day(const day_record_t *record)
{
    if (s_count < RECORDS_STORE_CAPACITY) {
        s_days[s_count++] = *record;
        return;
    }
    size_t oldest = 0;
    for (size_t i = 1; i < s_count; i++) {
        if (s_days[i].day < s_days[oldest].day) oldest = i;
    }
    if (record->day > s_days[oldest].day) s_days[oldest] = *record;
}

// See records_store.h for this function's full contract.
esp_err_t records_store_backfill_one(const sensecap_credentials_t *creds, long utc_offset_s)
{
    if (strcmp(s_eui, creds->device_eui) != 0) {
        s_count = 0;
        strncpy(s_eui, creds->device_eui, sizeof(s_eui) - 1);
        s_eui[sizeof(s_eui) - 1] = '\0';
    }
    int32_t today = day_records_day_number(time(NULL), utc_offset_s);
    int32_t day = 0;
    bool found = false;
    for (int n = 1; n <= RECORDS_STORE_HISTORY_DAYS && !found; n++) {
        if (!is_stored(today - n)) {
            day = today - n;
            found = true;
        }
    }
    if (!found) return ESP_OK;

    // PSRAM, not stack: 320 points × 16 bytes.
    sensecap_history_point_t *points = heap_caps_malloc(DAY_POINTS_MAX * sizeof(*points), MALLOC_CAP_SPIRAM);
    if (points == NULL) return ESP_ERR_NO_MEM;
    time_t start = day_records_day_start(day, utc_offset_s);
    time_t end = day_records_day_start(day + 1, utc_offset_s);
    day_record_t record = {.day = day};
    static const char *const IDS[] = {"4097", "4191", "4213"};
    esp_err_t err = ESP_OK;
    for (size_t i = 0; i < sizeof(IDS) / sizeof(IDS[0]) && err == ESP_OK; i++) {
        size_t count = 0;
        err = sensecap_client_fetch_history_range(creds, IDS[i], start, end - 1, points, DAY_POINTS_MAX, &count);
        if (err == ESP_OK) day_records_add_series(&record, IDS[i], points, count, start, end);
    }
    heap_caps_free(points);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "backfilling day %ld failed: %s", (long)day, esp_err_to_name(err));
        return err;
    }
    store_day(&record);
    ESP_LOGI(TAG, "stored day %ld (%u stored)", (long)day, (unsigned)s_count);
    return persist();
}

// See records_store.h for this function's full contract.
void records_store_compute(long utc_offset_s, station_records_t *out)
{
    time_t now = time(NULL);
    int32_t today = day_records_day_number(now, utc_offset_s);
    time_t start = day_records_day_start(today, utc_offset_s);

    // Today's running summary from the 24-hour cache (static: ~5 KB, and
    // only ever used on the refresh task).
    static sensecap_history_point_t points[HISTORY_CACHE_MAX_POINTS];
    static double cumulative[HISTORY_CACHE_MAX_POINTS];
    day_record_t today_record = {.day = today};
    size_t count = 0;
    if (history_cache_get("4097", points, HISTORY_CACHE_MAX_POINTS, &count)) {
        day_records_add_series(&today_record, "4097", points, count, start, now + 1);
    }
    if (history_cache_get("4191", points, HISTORY_CACHE_MAX_POINTS, &count)) {
        day_records_add_series(&today_record, "4191", points, count, start, now + 1);
    }
    // Rain: the cache holds trailing totals, but also the running
    // cumulative behind each point — today's rain is its rise since
    // midnight.
    bool has_cumulative = false;
    if (history_cache_get_rain(points, cumulative, HISTORY_CACHE_MAX_POINTS, &count, &has_cumulative) && has_cumulative) {
        size_t first = count;
        for (size_t i = 0; i < count; i++) {
            if (points[i].time >= start) { first = i; break; }
        }
        if (first < count) {
            double rain = cumulative[count - 1] - cumulative[first];
            today_record.rain = (float)(rain > 0 ? rain : 0);
            today_record.flags |= DAY_RECORD_HAS_RAIN;
        }
    }

    static day_record_t merged[RECORDS_STORE_CAPACITY + 1];
    size_t n = 0;
    for (size_t i = 0; i < s_count; i++) {
        if (s_days[i].day != today) merged[n++] = s_days[i];
    }
    if (today_record.flags != 0) merged[n++] = today_record;
    day_records_compute(merged, n, today, out);
}
