#pragma once

#include <stddef.h>
#include <stdbool.h>
#include <time.h>
#include "esp_err.h"
#include "../storage/credentials_store.h"

// Maximum length in bytes (including the terminating NUL) of a reading's
// display label (e.g. "Barometric Pressure"). A label from
// format/measurement.h longer than this is truncated by the strncpy()
// call that populates it.
#define SENSECAP_READING_LABEL_MAX 48
// Maximum length in bytes (including the terminating NUL) of a reading's
// unit string (e.g. "\xC2\xB0""C"). Same truncation behavior as
// SENSECAP_READING_LABEL_MAX above.
#define SENSECAP_READING_UNIT_MAX 16
// Maximum length in bytes (including the terminating NUL) of a
// measurement_id string. SenseCAP measurement_ids observed in practice
// are 4-digit decimal numbers (well under this limit); a longer value is
// truncated by the strncpy() calls that populate it. Sized at 20 (not
// just enough for a 4-digit id) to also comfortably fit this app's own
// non-SenseCAP sentinel ids: ui/tile.c's AIR_QUALITY_ID ("air_quality",
// 11 characters) and its four ONBOARD_SENSOR_IDS (see
// sensor/onboard_sensor.h; the longest, "indoor_humidity", is 15).
//
// This constant used to be 8 — enough for a numeric id, but one byte too
// small for "air_quality" itself once its terminating NUL is counted:
// every strncpy() call that copies a measurement_id truncates to
// `sizeof(buffer) - 1` bytes, so at 8 that meant "air_quality" was
// silently stored as "air_qua" everywhere a tile_data_t/
// history_cache_entry_t held it. That truncation was self-consistent
// within ui/tile.c and net/history_cache.c (both truncate to the exact
// same 7 characters, so a cache lookup using a tile's own truncated id
// as its key still matched), but ui/history_chart.c compares an
// incoming measurement_id against its own separately-declared
// `AIR_QUALITY_ID = "air_quality"` *string literal* (never truncated —
// it's just a pointer, never copied into a fixed buffer), so
// `strcmp("air_qua", "air_quality")` never matched: the Air Quality
// chart's title fell through to measurement_info_for()'s generic
// fallback ("Measurement air_qua") instead of showing "Air Quality",
// even though (by the coincidental self-consistent-truncation above)
// the chart's actual plotted data and Y-axis units were unaffected.
// Found via source reading while adding the onboard-sensor tiles (this
// constant needed enlarging regardless, to fit their own longer
// sentinel ids) — not confirmed as an on-screen symptom against
// physical hardware, since this app's earlier "verified on hardware"
// pass evidently never happened to tap the Air Quality tile specifically
// while watching for a mislabeled title.
#define SENSECAP_MEASUREMENT_ID_MAX 20

// One reading, as shown on one dashboard tile — mirrors Reading.swift.
typedef struct {
    // SenseCAP's numeric measurement_id, as a NUL-terminated decimal
    // string (e.g. "4097"). At most SENSECAP_MEASUREMENT_ID_MAX - 1
    // characters plus the NUL.
    char measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
    // Human-readable tile title, from format/measurement.h — see
    // SENSECAP_READING_LABEL_MAX for its size limit.
    char label[SENSECAP_READING_LABEL_MAX];
    // SenseCAP's own unit string for this reading — see
    // SENSECAP_READING_UNIT_MAX for its size limit; may be empty ("").
    char unit[SENSECAP_READING_UNIT_MAX];
    // The measurement's numeric value, in SenseCAP's own native unit for
    // this measurement_id (no client-side unit conversion is applied
    // here — see format/unit_conversion.h's doc comment). Any finite
    // double; sign/magnitude/precision are whatever SenseCAP reported.
    double value;
    // Seconds since epoch (UTC) — parsed from SenseCAP's ISO-8601
    // timestamp. Callers relying on this must have called
    // `setenv("TZ", "UTC0", 1); tzset();` once at startup (done in
    // app_main.c) since parsing goes through mktime(). 0 if the
    // timestamp SenseCAP returned failed to parse (see
    // net/http_time.h's http_time_parse_iso8601_utc()).
    time_t time;
} sensecap_reading_t;

// One history chart point — mirrors HistoryPoint.swift.
typedef struct {
    // Seconds since epoch (UTC) this point was recorded at — same
    // parsing/failure-value caveats as sensecap_reading_t.time above.
    time_t time;
    // The measurement's numeric value at `time`, in SenseCAP's/
    // Open-Meteo's own native unit — any finite double.
    double value;
} sensecap_history_point_t;

// The station's own registered position/name — mirrors DeviceInfo.swift.
typedef struct {
    bool has_position; // false (not an error) if SenseCAP has none on file
    // Degrees, valid range [-90, 90]. Only meaningful when has_position
    // is true; 0 (a valid equatorial latitude, but never actually set by
    // this code path) when has_position is false.
    double latitude;
    // Degrees, valid range [-180, 180]. Only meaningful when
    // has_position is true; same 0-when-unset caveat as latitude above.
    double longitude;
    char name[64]; // empty string if SenseCAP has no device_name on file
} sensecap_device_info_t;

// Fetches the latest reading for every measurement the device reports —
// mirrors SenseCAPClient.fetchLatestReadings() in
// ios/SenseCAP_Weather/Networking/SenseCAPClient.swift. Readings land in
// out_readings in whatever order SenseCAP returns them; ordering them by
// measurement_priority_rank() (format/measurement.h) is the UI layer's
// job, same division of labor as iOS's DashboardView vs. Measurement.swift.
//
// creds: pointer to this device's saved SenseCAP credentials; must not be
// NULL, and its device_eui field must already be populated.
// out_readings: caller-owned array to fill with up to max_readings
// entries; must not be NULL, and must have room for at least
// max_readings elements.
// max_readings: capacity of out_readings, in elements. Any value >= 0 is
// accepted; readings beyond this count are silently dropped (matching
// this device's fixed, small-RAM budget) rather than treated as an error.
// out_count: pointer to a size_t the actual number of readings written
// (0..max_readings) is stored into; must not be NULL. Set to 0 before
// any possibility of failure, so callers can safely read *out_count even
// after an error return.
//
// Returns ESP_OK and sets *out_count on success (readings beyond
// max_readings are silently dropped, matching this device's fixed,
// small-RAM budget), or an error if the request/parse/SenseCAP-API-level
// call failed. Possible non-OK returns include ESP_ERR_NO_MEM (response
// buffer allocation failed), ESP_ERR_HTTP_CONNECT/other esp_err_t values
// from the underlying HTTP request, and ESP_ERR_INVALID_RESPONSE
// (malformed JSON or a SenseCAP API-level error code).
esp_err_t sensecap_client_fetch_latest_readings(const sensecap_credentials_t *creds,
                                                 sensecap_reading_t *out_readings,
                                                 size_t max_readings,
                                                 size_t *out_count);

// Fetches the last 24 hours of history for one measurement — mirrors
// SenseCAPClient.fetchHistory(measurementID:range:) with its range fixed
// to 24h (the 7d/30d presets it also offered were dropped here: they
// never worked reliably on this device and 24h covers this screen's
// actual use case — see indicator/README.md's "History is 24h only" for
// why). Points are written ascending by time (points beyond max_points
// are dropped).
//
// creds: pointer to this device's saved SenseCAP credentials; must not
// be NULL, and its device_eui field must already be populated.
// measurement_id: NUL-terminated SenseCAP measurement_id string (e.g.
// "4097") to fetch history for; must not be NULL. An id SenseCAP doesn't
// recognize simply yields an empty (or SenseCAP-error) result, not a
// crash.
// out_points: caller-owned array to fill with up to max_points entries,
// ascending by time; must not be NULL, and must have room for at least
// max_points elements.
// max_points: capacity of out_points, in elements. Any value >= 0 is
// accepted; points beyond this count are dropped (the fetch itself
// already requests at most HISTORY_LIMIT — 288 — points from SenseCAP,
// so max_points only matters if it's smaller than that).
// out_count: pointer to a size_t the actual number of points written
// (0..max_points) is stored into; must not be NULL. Set to 0 before any
// possibility of failure, so callers can safely read *out_count even
// after an error return.
// lead_in_seconds: extra history to fetch from *before* the fixed 24-hour
// window, for a caller that needs earlier readings to compute the values
// it displays. Valid range: [0, LONG_MAX]; 0 means "just the 24 hours"
// and is what every caller but one passes. Rain Accumulation is that one
// caller: each of its cached points is a 24-hour trailing total, so
// net/history_cache.c asks for a further
// RAIN_TRAILING_WINDOW_SECONDS of readings behind the window it charts
// (see format/rain_accumulation.h). The `limit` sent to SenseCAP is
// scaled by the same proportion, so a lead-in can't push the window's own
// points past that cap.
//
// Returns: ESP_OK and sets *out_count on success (which may be 0 if
// SenseCAP has no data in the requested window for this measurement — not
// treated as an error), or an error if the request/parse/SenseCAP-API-level
// call failed. Possible non-OK returns include ESP_ERR_NO_MEM (response
// buffer allocation failed), ESP_ERR_HTTP_CONNECT/other esp_err_t values
// from the underlying HTTP request, and ESP_ERR_INVALID_RESPONSE
// (malformed/truncated JSON or a SenseCAP API-level error code).
esp_err_t sensecap_client_fetch_history(const sensecap_credentials_t *creds,
                                         const char *measurement_id,
                                         sensecap_history_point_t *out_points,
                                         size_t max_points,
                                         size_t *out_count,
                                         long lead_in_seconds);

// Fetches one measurement's readings between two moments — used by
// storage/records_store.c to summarize one complete past day for the
// Records card. Same parsing, ordering, truncation and error contract as
// sensecap_client_fetch_history(); the `limit` sent is HISTORY_LIMIT
// scaled to the window (288 per 24 hours).
// creds/measurement_id/out_points/max_points/out_count: as in
// sensecap_client_fetch_history().
// start/end: the window, real Unix seconds (UTC); start <= end.
// Returns: as sensecap_client_fetch_history().
esp_err_t sensecap_client_fetch_history_range(const sensecap_credentials_t *creds,
                                               const char *measurement_id, time_t start, time_t end,
                                               sensecap_history_point_t *out_points, size_t max_points,
                                               size_t *out_count);

// Fetches the station's own registered position and display name —
// mirrors SenseCAPClient.fetchDeviceInfo(); feeds net/air_quality_client.h
// and the dashboard's title bar. out->has_position is false (not an
// error) when SenseCAP has no position on file for this device.
//
// creds: pointer to this device's saved SenseCAP credentials; must not
// be NULL, and its device_eui field must already be populated.
// out: pointer to a caller-owned sensecap_device_info_t to fill in on
// success; must not be NULL. Zeroed at the start of the call, so a
// partially-completed result (e.g. has_position left false) is still
// well-defined even if a later step fails.
//
// Returns: ESP_OK on success (out->has_position may still be false — see
// above, that's not itself a failure), or an error if the request/parse/
// SenseCAP-API-level call failed, or if SenseCAP has no device record at
// all for this device_eui (ESP_ERR_NOT_FOUND — distinct from "no
// position on file," which is a normal ESP_OK case). Possible non-OK
// returns include ESP_ERR_NO_MEM, ESP_ERR_HTTP_CONNECT/other esp_err_t
// values from the underlying HTTP request, ESP_ERR_INVALID_RESPONSE, and
// ESP_ERR_NOT_FOUND.
esp_err_t sensecap_client_fetch_device_info(const sensecap_credentials_t *creds,
                                             sensecap_device_info_t *out);

// The station's own health, as SenseCAP's view_device_running_status
// reports it — feeds the dashboard's "no new readings / offline / battery
// low" banner (see format/station_health.h). Mirrors StationStatus.swift.
typedef struct {
    // Whether SenseCAP considers the station online (online_status 1).
    bool online;
    // Whether SenseCAP flags the battery as low (battery_status 0).
    bool battery_low;
    // Battery level 0–100 (battery_digit), or -1 if not reported.
    int battery_percent;
    // How often the station reports, in minutes (report_frequency), or 0
    // when SenseCAP doesn't know (it sends -1 or 0 then).
    int report_interval_minutes;
} sensecap_station_status_t;

// Fetches the station's status via SenseCAP's Device Management API
// (POST /view_device_running_status with {"device_euis":[eui]}, the same
// request shape as sensecap_client_fetch_device_info()). Blocking — call
// from a worker task (refresh_task), never lvgl_task.
// creds: the saved credentials; must not be NULL.
// out: caller-owned struct filled in on success; must not be NULL. Zeroed
// first (battery_percent then set to -1).
// Returns: ESP_OK on success; ESP_ERR_NO_MEM, an HTTP-layer esp_err_t,
// ESP_ERR_INVALID_RESPONSE (unparseable body or a non-"0" code), or
// ESP_ERR_NOT_FOUND (no device entry) on failure.
esp_err_t sensecap_client_fetch_station_status(const sensecap_credentials_t *creds,
                                                sensecap_station_status_t *out);
