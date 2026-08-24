#pragma once

// Mirrors ios/WeatherStation/Formatting/UnitConversion.swift's constants
// exactly, so a reading looks the same on the Indicator as everywhere
// else. v1 has no on-device unit picker (see README.md's "Scope for v1")
// — these are here so the tile/chart code has somewhere to call into once
// one exists, using the same defaults iOS ships with (Fahrenheit, inHg,
// knots — see UnitPreferenceKeys in UnitPreferences.swift).

double uc_celsius_to_fahrenheit(double celsius);
double uc_pascals_to_inhg(double pascals);
double uc_pascals_to_mmhg(double pascals);
double uc_pascals_to_hpa(double pascals);
double uc_mps_to_knots(double meters_per_second);
double uc_mps_to_mph(double meters_per_second);
double uc_mps_to_kph(double meters_per_second);
// Whimsical unit, included for parity with SpeedUnit.smootsPerFortnight —
// see that case's doc comment in UnitPreferences.swift for why it exists.
double uc_mps_to_smoots_per_fortnight(double meters_per_second);
