#include "unit_conversion.h"

#include <math.h>

// Length of one smoot in meters — a fixed physical-constant-like value,
// not user-configurable (see UnitPreferences.swift's
// SpeedUnit.smootsPerFortnight for why this whimsical unit exists at
// all). Always 1.7018; only ever read, never modified.
static const double kSmootMeters = 1.7018;
// Length of one fortnight in seconds (14 days x 24 hours x 3600 seconds).
// Always 1209600.0; only ever read, never modified.
static const double kFortnightSeconds = 14.0 * 24.0 * 3600.0;

// Rounds `value` to a fixed number of decimal places, expressed as a
// power-of-ten multiplier rather than a decimal-place count directly
// (e.g. pass 10.0 for 1 decimal place, 100.0 for 2).
// value: any finite double to round.
// places_factor: a positive power of ten (10.0, 100.0, ...) — the caller
// is responsible for passing a sane value; 0 or a negative value would
// produce a divide-by-zero or sign-flipped result respectively, but every
// call site below only ever passes 10.0 or 100.0.
// Returns: `value` rounded to the nearest 1/places_factor.
static double round_to(double value, double places_factor)
{
    return round(value * places_factor) / places_factor;
}

double uc_celsius_to_fahrenheit(double celsius)
{
    return round_to(celsius * 9.0 / 5.0 + 32.0, 10.0);
}

double uc_pascals_to_inhg(double pascals)
{
    return round_to(pascals * 0.0002953, 100.0);
}

double uc_pascals_to_mmhg(double pascals)
{
    return round_to(pascals / 133.322, 10.0);
}

double uc_pascals_to_hpa(double pascals)
{
    return round_to(pascals / 100.0, 10.0);
}

double uc_mps_to_knots(double meters_per_second)
{
    return round_to(meters_per_second * 1.943844, 10.0);
}

double uc_mps_to_mph(double meters_per_second)
{
    return round_to(meters_per_second * 2.236936, 10.0);
}

double uc_mps_to_kph(double meters_per_second)
{
    return round_to(meters_per_second * 3.6, 10.0);
}

double uc_mps_to_smoots_per_fortnight(double meters_per_second)
{
    return round(meters_per_second * kFortnightSeconds / kSmootMeters);
}
