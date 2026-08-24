#pragma once

#include <stddef.h>
#include <stdbool.h>
#include <time.h>
#include "esp_err.h"
#include "../storage/credentials_store.h"

#define SENSECAP_READING_LABEL_MAX 48
#define SENSECAP_READING_UNIT_MAX 16
#define SENSECAP_MEASUREMENT_ID_MAX 8

// One reading, as shown on one dashboard tile — mirrors Reading.swift.
typedef struct {
    char measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
    char label[SENSECAP_READING_LABEL_MAX];
    char unit[SENSECAP_READING_UNIT_MAX];
    double value;
    // Seconds since epoch (UTC) — parsed from SenseCAP's ISO-8601
    // timestamp. Callers relying on this must have called
    // `setenv("TZ", "UTC0", 1); tzset();` once at startup (done in
    // app_main.c) since parsing goes through mktime().
    time_t time;
} sensecap_reading_t;

// One history chart point — mirrors HistoryPoint.swift.
typedef struct {
    time_t time;
    double value;
} sensecap_history_point_t;

// Mirrors HistoryRange's presets in Reading.swift.
typedef enum {
    SENSECAP_HISTORY_RANGE_24H,
    SENSECAP_HISTORY_RANGE_7D,
    SENSECAP_HISTORY_RANGE_30D,
} sensecap_history_range_t;

// The station's own registered position/name — mirrors DeviceInfo.swift.
typedef struct {
    bool has_position; // false (not an error) if SenseCAP has none on file
    double latitude;
    double longitude;
    char name[64]; // empty string if SenseCAP has no device_name on file
} sensecap_device_info_t;

// Fetches the latest reading for every measurement the device reports —
// mirrors SenseCAPClient.fetchLatestReadings() in
// ios/WeatherStation/Networking/SenseCAPClient.swift. Readings land in
// out_readings in whatever order SenseCAP returns them; ordering them by
// measurement_priority_rank() (format/measurement.h) is the UI layer's
// job, same division of labor as iOS's DashboardView vs. Measurement.swift.
//
// Returns ESP_OK and sets *out_count on success (readings beyond
// max_readings are silently dropped, matching this device's fixed,
// small-RAM budget), or an error if the request/parse/SenseCAP-API-level
// call failed.
esp_err_t sensecap_client_fetch_latest_readings(const sensecap_credentials_t *creds,
                                                 sensecap_reading_t *out_readings,
                                                 size_t max_readings,
                                                 size_t *out_count);

// Fetches history for one measurement over a preset range — mirrors
// SenseCAPClient.fetchHistory(measurementID:range:). Points are written
// ascending by time (points beyond max_points are dropped).
esp_err_t sensecap_client_fetch_history(const sensecap_credentials_t *creds,
                                         const char *measurement_id,
                                         sensecap_history_range_t range,
                                         sensecap_history_point_t *out_points,
                                         size_t max_points,
                                         size_t *out_count);

// Fetches the station's own registered position and display name —
// mirrors SenseCAPClient.fetchDeviceInfo(); feeds net/air_quality_client.h
// and the dashboard's title bar. out->has_position is false (not an
// error) when SenseCAP has no position on file for this device.
esp_err_t sensecap_client_fetch_device_info(const sensecap_credentials_t *creds,
                                             sensecap_device_info_t *out);
