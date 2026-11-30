#include "derived.h"

#include <math.h>

// Air temperature at or above which the heat index is defined, °F. Fixed.
#define HEAT_INDEX_MIN_F 80.0
// Air temperature at or below which the wind chill is defined, °F. Fixed.
#define WIND_CHILL_MAX_F 50.0
// Wind speed at or above which the wind chill is defined, mph. Fixed.
#define WIND_CHILL_MIN_MPH 3.0
// m/s to mph. Fixed.
#define MPS_TO_MPH 2.236936
// Solar constant, MJ m⁻² min⁻¹ (FAO-56 eq. 21). Fixed.
#define SOLAR_CONSTANT 0.0820
// MJ m⁻² day⁻¹ to mm/day of evaporation (FAO-56 eq. 20). Fixed.
#define MJ_TO_MM 0.408

// Rounds to one decimal place, halves away from zero.
static double round1(double v)
{
    return round(v * 10.0) / 10.0;
}

// See derived.h for this function's full contract.
bool derived_heat_index_c(double air_c, double rh, double *out_c)
{
    double t = air_c * 9 / 5 + 32;
    if (t < HEAT_INDEX_MIN_F) {
        return false;
    }
    double hi = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094);
    if ((hi + t) / 2 >= 80) {
        hi = -42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
            - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
            + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh;
        if (rh < 13 && t <= 112) {
            hi -= (13 - rh) / 4 * sqrt((17 - fabs(t - 95)) / 17);
        } else if (rh > 85 && t <= 87) {
            hi += (rh - 85) / 10 * ((87 - t) / 5);
        }
    }
    *out_c = round1((hi - 32) * 5 / 9);
    return true;
}

// See derived.h for this function's full contract.
bool derived_wind_chill_c(double air_c, double wind_mps, double *out_c)
{
    double t = air_c * 9 / 5 + 32;
    double mph = wind_mps * MPS_TO_MPH;
    if (t > WIND_CHILL_MAX_F || mph < WIND_CHILL_MIN_MPH) {
        return false;
    }
    double v = pow(mph, 0.16);
    double f = 35.74 + 0.6215 * t - 35.75 * v + 0.4275 * t * v;
    *out_c = round1((f - 32) * 5 / 9);
    return true;
}

// See derived.h for this function's full contract.
void derived_degree_days(double min_c, double max_c, double *heating, double *cooling)
{
    double mean = (min_c + max_c) / 2;
    *heating = fmax(0, DERIVED_DEGREE_DAY_BASE_C - mean);
    *cooling = fmax(0, mean - DERIVED_DEGREE_DAY_BASE_C);
}

// See derived.h for this function's full contract.
double derived_extraterrestrial_radiation(double latitude, int day_of_year)
{
    double phi = latitude * M_PI / 180;
    double dr = 1 + 0.033 * cos(2 * M_PI * day_of_year / 365);
    double delta = 0.409 * sin(2 * M_PI * day_of_year / 365 - 1.39);
    double x = -tan(phi) * tan(delta);
    if (x > 1) x = 1;
    if (x < -1) x = -1;
    double ws = acos(x);
    double ra = 24 * 60 / M_PI * SOLAR_CONSTANT * dr
        * (ws * sin(phi) * sin(delta) + cos(phi) * cos(delta) * sin(ws));
    return fmax(0, ra);
}

// See derived.h for this function's full contract.
double derived_hargreaves_et0(double min_c, double max_c, double latitude, int day_of_year)
{
    double ra = MJ_TO_MM * derived_extraterrestrial_radiation(latitude, day_of_year);
    double spread = fmax(0, max_c - min_c);
    double mean = (min_c + max_c) / 2;
    return round1(fmax(0, 0.0023 * (mean + 17.8) * sqrt(spread) * ra));
}
