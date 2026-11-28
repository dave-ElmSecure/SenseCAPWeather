#include "feels_like.h"

#include <math.h>

// The NWS heat index.
// t: air temperature, °F.
// rh: relative humidity, 0–100 %.
// Returns: the heat index, °F.
static double heat_index_f(double t, double rh)
{
    double simple = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094);
    if ((simple + t) / 2 < 80) {
        return simple;
    }
    double hi = -42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh - 0.00683783 * t * t -
                0.05481717 * rh * rh + 0.00122874 * t * t * rh + 0.00085282 * t * rh * rh -
                0.00000199 * t * t * rh * rh;
    if (rh < 13 && t >= 80 && t <= 112) {
        hi -= ((13 - rh) / 4) * sqrt((17 - fabs(t - 95)) / 17);
    } else if (rh > 85 && t >= 80 && t <= 87) {
        hi += ((rh - 85) / 10) * ((87 - t) / 5);
    }
    return hi;
}

// See feels_like.h for this function's full contract.
bool feels_like_c(double air_c, bool has_humidity, double humidity, bool has_wind, double wind_mps, double *out_c)
{
    double temp_f = air_c * 9 / 5 + 32;
    bool applies = false;
    double feels_f = 0;
    if (temp_f <= 50 && has_wind) {
        double wind_mph = wind_mps * 2.236936;
        if (wind_mph >= 3) {
            double v = pow(wind_mph, 0.16);
            feels_f = 35.74 + 0.6215 * temp_f - 35.75 * v + 0.4275 * temp_f * v;
            applies = true;
        }
    } else if (temp_f >= 80 && has_humidity) {
        feels_f = heat_index_f(temp_f, humidity);
        applies = true;
    }
    if (!applies || fabs(feels_f - temp_f) < FEELS_LIKE_MIN_DIFFERENCE_F) {
        return false;
    }
    *out_c = round((feels_f - 32) * 5 / 9 * 10) / 10;
    return true;
}
