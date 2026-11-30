#pragma once

#include <stdbool.h>

// Derived values for the Derived card: NWS heat index and wind chill (each
// shown whenever it's defined — unlike format/feels_like.h's single
// figure), heating/cooling degree days, and Hargreaves reference
// evapotranspiration. All metric. A C port of apache/cgi-bin/_derived.py
// and Models/DerivedValues.swift. Pure maths; host-testable.

// Degree-day base: 65 °F (18.333 °C), the US convention. Fixed.
#define DERIVED_DEGREE_DAY_BASE_C ((65.0 - 32.0) * 5.0 / 9.0)

// The NWS heat index.
// air_c: air temperature, °C; humidity: relative humidity, %, [0, 100].
// out_c: set to the heat index in °C (rounded to 0.1) on success; must
// not be NULL.
// Returns: true if defined (air ≥ 80 °F), false otherwise.
bool derived_heat_index_c(double air_c, double humidity, double *out_c);

// The NWS (2001) wind chill.
// air_c: °C; wind_mps: wind speed, m/s, ≥ 0.
// out_c: set to the wind chill in °C (0.1) on success; must not be NULL.
// Returns: true if defined (air ≤ 50 °F and wind ≥ 3 mph).
bool derived_wind_chill_c(double air_c, double wind_mps, double *out_c);

// Heating and cooling degree days for one day by the mean-temperature
// method, °C·days, each ≥ 0.
// min_c/max_c: the day's range; heating/cooling: outputs, must not be NULL.
void derived_degree_days(double min_c, double max_c, double *heating, double *cooling);

// Daily extraterrestrial radiation Ra (FAO-56 eqs. 21–25), MJ m⁻² day⁻¹.
// latitude: degrees north; day_of_year: 1–366. Returns: Ra, ≥ 0.
double derived_extraterrestrial_radiation(double latitude, int day_of_year);

// Hargreaves–Samani reference evapotranspiration (FAO-56 eq. 52).
// min_c/max_c: the day's range; latitude: degrees; day_of_year: 1–366.
// Returns: ET₀ in mm/day, rounded to 0.1, ≥ 0.
double derived_hargreaves_et0(double min_c, double max_c, double latitude, int day_of_year);
