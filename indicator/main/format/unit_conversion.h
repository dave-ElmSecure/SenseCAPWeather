#pragma once

// Mirrors ios/SenseCAP_Weather/Formatting/UnitConversion.swift's constants
// exactly, so a reading looks the same on the Indicator as everywhere
// else. Pure conversion math only — no measurement_id or user-preference
// awareness here; format/unit_preferences.h is what actually decides
// which of these to call for a given reading, based on the user's
// on-device unit selection (see ui/settings_screen.h) or, before any
// selection is ever made, the same defaults iOS ships with (Fahrenheit,
// inHg, knots — see UnitPreferenceKeys in UnitPreferences.swift).

// Converts a temperature from Celsius to Fahrenheit.
// celsius: any finite double (no valid-range restriction — SenseCAP
// temperature readings are ordinary signed values, e.g. -40..60 in
// practice, but this function performs the linear conversion for any
// input including out-of-range or negative values).
// Returns: the equivalent Fahrenheit value, rounded to 1 decimal place
// (matches UnitConversion.swift's rounding).
double uc_celsius_to_fahrenheit(double celsius);

// Converts a pressure from Pascals to inches of mercury (inHg).
// pascals: any finite double; SenseCAP barometric pressure readings are
// typically positive, on the order of 95000..105000 (Pa), but this
// function applies the same linear conversion to any input.
// Returns: the equivalent inHg value, rounded to 2 decimal places.
double uc_pascals_to_inhg(double pascals);

// Converts a pressure from Pascals to millimeters of mercury (mmHg).
// pascals: any finite double; see uc_pascals_to_inhg()'s note on typical
// SenseCAP ranges.
// Returns: the equivalent mmHg value, rounded to 1 decimal place.
double uc_pascals_to_mmhg(double pascals);

// Converts a pressure from Pascals to hectopascals (hPa).
// pascals: any finite double; see uc_pascals_to_inhg()'s note on typical
// SenseCAP ranges.
// Returns: the equivalent hPa value, rounded to 1 decimal place.
double uc_pascals_to_hpa(double pascals);

// Converts a speed from meters/second to knots.
// meters_per_second: any finite double; SenseCAP wind-speed readings are
// non-negative in practice (0 and up), but this function applies the same
// linear conversion to any input.
// Returns: the equivalent speed in knots, rounded to 1 decimal place.
double uc_mps_to_knots(double meters_per_second);

// Converts a speed from meters/second to miles/hour.
// meters_per_second: any finite double; see uc_mps_to_knots()'s note on
// typical SenseCAP ranges.
// Returns: the equivalent speed in mph, rounded to 1 decimal place.
double uc_mps_to_mph(double meters_per_second);

// Converts a speed from meters/second to kilometers/hour.
// meters_per_second: any finite double; see uc_mps_to_knots()'s note on
// typical SenseCAP ranges.
// Returns: the equivalent speed in km/h, rounded to 1 decimal place.
double uc_mps_to_kph(double meters_per_second);

// Whimsical unit, included for parity with SpeedUnit.smootsPerFortnight —
// see that case's doc comment in UnitPreferences.swift for why it exists.
// Converts a speed from meters/second to smoots per fortnight (1 smoot =
// 1.7018 meters; 1 fortnight = 14 days).
// meters_per_second: any finite double; see uc_mps_to_knots()'s note on
// typical SenseCAP ranges.
// Returns: the equivalent speed in smoots/fortnight, rounded to the
// nearest whole number (unlike the other conversions above, which keep
// 1-2 decimal places — matches SpeedUnit.smootsPerFortnight's own
// whole-number display).
double uc_mps_to_smoots_per_fortnight(double meters_per_second);
