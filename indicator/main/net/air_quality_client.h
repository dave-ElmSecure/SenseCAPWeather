#pragma once

#include <stddef.h>
#include <time.h>
#include "esp_err.h"
#include "sensecap_client.h" // sensecap_history_point_t

// Open-Meteo Air Quality API (https://open-meteo.com/en/docs/air-quality-api)
// — free, no API key, global coverage. Mirrors
// ios/WeatherStation/Networking/AirQualityClient.swift /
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
    int aqi; // US AQI
    double pm2_5;   // -1 if Open-Meteo didn't report it
    double pm10;    // -1 if Open-Meteo didn't report it
    time_t time;
} air_quality_reading_t;

// Fetches the current AQI/PM reading for a coordinate — mirrors
// AirQualityClient.fetchCurrent(latitude:longitude:).
esp_err_t air_quality_client_fetch_current(double latitude, double longitude, air_quality_reading_t *out);

// Fetches the last 24 hours of AQI history for a coordinate, ascending by
// time — mirrors AirQualityClient.fetchHistory(latitude:longitude:range:)
// with its range fixed to 24h (the 7d/30d presets it also offered were
// dropped here — see sensecap_client.h's fetch_history doc comment for why).
esp_err_t air_quality_client_fetch_history(double latitude, double longitude,
                                            sensecap_history_point_t *out_points,
                                            size_t max_points,
                                            size_t *out_count);
