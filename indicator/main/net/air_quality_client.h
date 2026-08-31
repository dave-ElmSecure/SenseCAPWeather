#pragma once

#include <stddef.h>
#include <time.h>
#include "esp_err.h"
#include "sensecap_client.h" // sensecap_history_point_t

// Open-Meteo Air Quality API (https://open-meteo.com/en/docs/air-quality-api)
// — free, no API key, global coverage. Mirrors
// ios/SenseCAP_Weather/Networking/AirQualityClient.swift /
// apache/cgi-bin/_air_quality.py: SenseCAP has no air-quality sensor of
// its own, so this talks to an external, location-based source directly,
// using the station's own registered SenseCAP position (see
// sensecap_client_fetch_device_info()) as the location — never the
// Indicator's own location (it has no GPS, and no case for one: unlike
// the iOS app's now-removed CoreLocation option, there's nothing here
// that could disagree with the web dashboard's numbers). Only the
// forecast-tile-adjacent fetchForecast() equivalent is omitted — NWS/
// Open-Meteo forecast screens are out of scope for v1 (see README.md's
// "Scope for v1").

typedef struct {
    // US AQI (Air Quality Index), Open-Meteo's `us_aqi` field. Valid
    // range per the EPA scale is 0-500+ (values above 500 are possible
    // in extreme conditions and are passed through unmodified).
    int aqi;
    // PM2.5 concentration in micrograms/m^3 (non-negative in practice),
    // or -1 if Open-Meteo didn't report it for this point.
    double pm2_5;
    // PM10 concentration in micrograms/m^3 (non-negative in practice),
    // or -1 if Open-Meteo didn't report it for this point.
    double pm10;
    // Seconds since epoch (UTC) this reading was recorded/valid for —
    // parsed from Open-Meteo's naive timestamp string (see
    // net/http_time.h's http_time_parse_open_meteo()); 0 if that parse
    // failed.
    time_t time;
} air_quality_reading_t;

// Fetches the current AQI/PM reading for a coordinate — mirrors
// AirQualityClient.fetchCurrent(latitude:longitude:).
// latitude: degrees, valid range [-90, 90] — the station's own
// registered position (see sensecap_client_fetch_device_info()).
// longitude: degrees, valid range [-180, 180].
// out: pointer to a caller-owned air_quality_reading_t to fill in;
// must not be NULL. Zeroed and its pm2_5/pm10 preset to -1 at the start
// of the call, so a partial result (missing pm2_5/pm10) is still
// well-defined even if the rest succeeds.
// Returns: ESP_OK on success, or an esp_err_t on failure — possible
// non-OK returns include ESP_ERR_NO_MEM (response buffer allocation
// failed), an esp_err_t from the underlying HTTP request (e.g.
// ESP_ERR_HTTP_CONNECT), or ESP_ERR_INVALID_RESPONSE (malformed JSON or
// a missing/non-numeric `us_aqi`/`time` field).
esp_err_t air_quality_client_fetch_current(double latitude, double longitude, air_quality_reading_t *out);

// Looks up the UTC offset (seconds east of UTC; negative for west) in
// effect right now at a coordinate, via Open-Meteo's `timezone=auto`
// parameter — used once at boot (see format/local_time.h) to let
// ui/dashboard_tileview.c's corner clock and ui/idle_screen.c show the
// station's own local wall-clock time instead of UTC, without touching
// the process's own TZ (still pinned to "UTC0" in app_main.c — see
// net/http_time.c's doc comment for why that has to stay UTC for
// SenseCAP/Open-Meteo timestamp parsing elsewhere in this app to keep
// working). Deliberately a separate, minimal request rather than adding
// `timezone=auto` to air_quality_client_fetch_current()'s/
// _fetch_history()'s own requests — doing that instead would shift
// those endpoints' `time`/`hourly.time` fields into local wall time,
// silently breaking net/http_time.c's http_time_parse_open_meteo(),
// which assumes every Open-Meteo timestamp it's ever given is UTC.
//
// latitude: degrees, valid range [-90, 90] — the station's own
// registered position (see sensecap_client_fetch_device_info()).
// longitude: degrees, valid range [-180, 180].
// out_offset_seconds: pointer to a long the looked-up offset is written
// into; must not be NULL. Typically in [-12*3600, +14*3600] for a real
// timezone, but this function doesn't validate the range — whatever
// Open-Meteo reports is passed through as-is.
//
// Returns: ESP_OK on success, or an esp_err_t on failure — possible
// non-OK returns include ESP_ERR_NO_MEM, an esp_err_t from the
// underlying HTTP request, or ESP_ERR_INVALID_RESPONSE (malformed JSON
// or a missing/non-numeric `utc_offset_seconds` field). On failure,
// *out_offset_seconds is left untouched — callers should leave the
// previously-set (or default, 0/UTC) offset in place rather than
// resetting it to some arbitrary value.
esp_err_t air_quality_client_fetch_utc_offset_seconds(double latitude, double longitude, long *out_offset_seconds);

// Fetches the last 24 hours of AQI history for a coordinate, ascending by
// time — mirrors AirQualityClient.fetchHistory(latitude:longitude:range:)
// with its range fixed to 24h (the 7d/30d presets it also offered were
// dropped here — see sensecap_client.h's fetch_history doc comment for why).
//
// latitude: degrees, valid range [-90, 90].
// longitude: degrees, valid range [-180, 180].
// out_points: caller-owned array to fill with up to max_points entries
// (each point's `value` is a `us_aqi` reading, not pm2_5/pm10 — this
// history endpoint only tracks AQI), ascending by time; must not be
// NULL, and must have room for at least max_points elements.
// max_points: capacity of out_points, in elements. Any value >= 0 is
// accepted; points beyond this count are dropped.
// out_count: pointer to a size_t the actual number of points written
// (0..max_points) is stored into; must not be NULL. Set to 0 before any
// possibility of failure.
//
// Returns: ESP_OK and sets *out_count on success (which may be 0 if
// Open-Meteo has no data in the window for this coordinate — not treated
// as an error), or an esp_err_t on failure — possible non-OK returns
// include ESP_ERR_NO_MEM, an esp_err_t from the underlying HTTP request,
// or ESP_ERR_INVALID_RESPONSE (malformed JSON or missing `hourly.time`/
// `hourly.us_aqi` arrays).
esp_err_t air_quality_client_fetch_history(double latitude, double longitude,
                                            sensecap_history_point_t *out_points,
                                            size_t max_points,
                                            size_t *out_count);
