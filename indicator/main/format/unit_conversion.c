#include "unit_conversion.h"

#include <math.h>

// One smoot, in meters (see UnitPreferences.swift's SpeedUnit.smootsPerFortnight).
static const double kSmootMeters = 1.7018;
// One fortnight, in seconds (14 days).
static const double kFortnightSeconds = 14.0 * 24.0 * 3600.0;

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
