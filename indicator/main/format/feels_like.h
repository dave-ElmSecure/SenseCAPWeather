#pragma once

// "Feels like" temperature for the Air Temperature tile — the US National
// Weather Service's wind chill and heat index formulas, from the station's
// own temperature, humidity, and wind speed. The Indicator's port of
// ios/SenseCAP_Weather/Models/FeelsLike.swift. Pure function; any task.

#include <stdbool.h>

// Smallest gap from the actual temperature worth showing, in °F: 1 °F —
// below that the line would just repeat the tile's own value.
#define FEELS_LIKE_MIN_DIFFERENCE_F 1.0

// Computes the feels-like temperature. Wind chill (NWS 2001) applies at or
// below 50 °F with wind of at least 3 mph; heat index at or above 80 °F
// (NWS's simple formula, then the Rothfusz regression with its low/high-
// humidity adjustments once the simple result reaches 80 °F).
// air_c: air temperature, °C ("4097"); any finite value.
// has_humidity: whether `humidity` is known ("4098" reported).
// humidity: relative humidity, 0–100 %; ignored unless has_humidity.
// has_wind: whether `wind_mps` is known ("4105" reported).
// wind_mps: wind speed, m/s; ignored unless has_wind.
// out_c: receives the feels-like temperature in °C, rounded to 0.1; must
// not be NULL; only written when this returns true.
// Returns: true if a formula applies and differs from the actual
// temperature by at least FEELS_LIKE_MIN_DIFFERENCE_F, false otherwise.
bool feels_like_c(double air_c, bool has_humidity, double humidity, bool has_wind, double wind_mps, double *out_c);
