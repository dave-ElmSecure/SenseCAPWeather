#include "astronomy.h"

#include <math.h>
#include <stddef.h>

// Julian Day of the J2000.0 epoch (2000-01-01 12:00 TT). Fixed.
#define J2000 2451545.0
// Julian Day of the Unix epoch (1970-01-01 00:00 UTC). Fixed.
#define UNIX_EPOCH_JD 2440587.5
// Altitude of the Sun's centre at rise/set, degrees: −0.833° (34′
// refraction plus 16′ semidiameter). Fixed.
#define SUN_HORIZON_DEG (-0.833)
// Spacing of the altitude samples across the day, seconds: 10 minutes —
// short enough that no rise/set pair can hide between two samples.
#define SAMPLE_STEP_S 600.0
// Bisection rounds per horizon crossing: 5 rounds of 600 s leaves ~19 s.
#define BISECT_STEPS 5
// Degrees to radians.
#define DEG (M_PI / 180.0)

// The eight phase names, each a 45° slice of elongation centred on 0°,
// 45°, 90°, …, in order from new moon.
static const char *const PHASE_NAMES[8] = {
    "New Moon", "Waxing Crescent", "First Quarter", "Waxing Gibbous",
    "Full Moon", "Waning Gibbous", "Last Quarter", "Waning Crescent",
};

// Wraps an angle into [0, 360).
// d: any finite degrees. Returns: the equivalent angle in [0, 360).
static double norm360(double d)
{
    double r = fmod(d, 360.0);
    return r < 0 ? r + 360.0 : r;
}

// Unix seconds to a Julian Day. t: any seconds. Returns: the Julian Day.
static double julian_day(double t)
{
    return t / 86400.0 + UNIX_EPOCH_JD;
}

// The Sun's apparent ecliptic longitude, degrees [0, 360).
// jd: Julian Day. Returns: the longitude.
static double sun_longitude(double jd)
{
    double n = jd - J2000;
    double l = 280.460 + 0.9856474 * n;
    double g = (357.528 + 0.9856003 * n) * DEG;
    return norm360(l + 1.915 * sin(g) + 0.020 * sin(2 * g));
}

// The Moon's ecliptic longitude [0, 360), latitude (±5.3°) and horizontal
// parallax (~0.9°–1.0°), degrees.
// jd: Julian Day; lon/lat/parallax: outputs, must not be NULL.
static void moon_ecliptic(double jd, double *lon, double *lat, double *parallax)
{
    double t = (jd - J2000) / 36525.0;
    double l = 218.32 + 481267.881 * t
        + 6.29 * sin((135.0 + 477198.87 * t) * DEG)
        - 1.27 * sin((259.3 - 413335.36 * t) * DEG)
        + 0.66 * sin((235.7 + 890534.22 * t) * DEG)
        + 0.21 * sin((269.9 + 954397.74 * t) * DEG)
        - 0.19 * sin((357.5 + 35999.05 * t) * DEG)
        - 0.11 * sin((186.5 + 966404.03 * t) * DEG);
    *lat = 5.13 * sin((93.3 + 483202.02 * t) * DEG)
        + 0.28 * sin((228.2 + 960400.89 * t) * DEG)
        - 0.28 * sin((318.3 + 6003.15 * t) * DEG)
        - 0.17 * sin((217.6 - 407332.21 * t) * DEG);
    *parallax = 0.9508
        + 0.0518 * cos((135.0 + 477198.87 * t) * DEG)
        + 0.0095 * cos((259.3 - 413335.36 * t) * DEG)
        + 0.0078 * cos((235.7 + 890534.22 * t) * DEG)
        + 0.0028 * cos((269.9 + 954397.74 * t) * DEG);
    *lon = norm360(l);
}

// A body's geocentric altitude, degrees, from ecliptic coordinates.
// lon/lat: ecliptic, degrees; jd: Julian Day; obs_lat/obs_lon: observer,
// degrees north/east. Returns: altitude in [-90, 90].
static double altitude(double lon, double lat, double jd, double obs_lat, double obs_lon)
{
    double eps = (23.439 - 0.0000004 * (jd - J2000)) * DEG;
    double l = lon * DEG, b = lat * DEG;
    double ra = atan2(sin(l) * cos(eps) - tan(b) * sin(eps), cos(l)) / DEG;
    double dec = asin(sin(b) * cos(eps) + cos(b) * sin(eps) * sin(l));
    double gmst = norm360(280.46061837 + 360.98564736629 * (jd - J2000));
    double h = (gmst + obs_lon - ra) * DEG;
    double s = sin(obs_lat * DEG) * sin(dec) + cos(obs_lat * DEG) * cos(dec) * cos(h);
    if (s > 1) s = 1;
    if (s < -1) s = -1;
    return asin(s) / DEG;
}

// Which body a horizon function measures.
typedef enum { BODY_SUN, BODY_MOON } body_t;

// Degrees the body is above its rise/set altitude (positive while up).
// body: which; t: Unix seconds; lat/lon: observer degrees.
static double above_horizon(body_t body, double t, double lat, double lon)
{
    double jd = julian_day(t);
    if (body == BODY_SUN) {
        return altitude(sun_longitude(jd), 0, jd, lat, lon) - SUN_HORIZON_DEG;
    }
    double ml, mb, p;
    moon_ecliptic(jd, &ml, &mb, &p);
    return altitude(ml, mb, jd, lat, lon) - (0.7275 * p - 0.5667);
}

// Narrows a crossing bracketed by [t0, t1]; rising means − to +.
// Returns: the crossing time, Unix seconds.
static double bisect(body_t body, double lat, double lon, double t0, double t1, bool rising)
{
    for (int i = 0; i < BISECT_STEPS; i++) {
        double mid = (t0 + t1) / 2;
        if ((above_horizon(body, mid, lat, lon) > 0) == rising) {
            t1 = mid;
        } else {
            t0 = mid;
        }
    }
    return (t0 + t1) / 2;
}

// The first rise and set of a body between start and end (Unix seconds).
static astronomy_rise_set_t find_rise_set(body_t body, double lat, double lon, double start, double end)
{
    astronomy_rise_set_t r = {0};
    double t_prev = start;
    bool above_prev = above_horizon(body, start, lat, lon) > 0;
    bool seen_above = above_prev;
    for (double t = start; t < end;) {
        t = fmin(t + SAMPLE_STEP_S, end);
        bool above = above_horizon(body, t, lat, lon) > 0;
        seen_above = seen_above || above;
        if (above && !above_prev && !r.has_rise) {
            r.rise = (time_t)bisect(body, lat, lon, t_prev, t, true);
            r.has_rise = true;
        } else if (above_prev && !above && !r.has_set) {
            r.set = (time_t)bisect(body, lat, lon, t_prev, t, false);
            r.has_set = true;
        }
        t_prev = t;
        above_prev = above;
    }
    bool none = !r.has_rise && !r.has_set;
    r.up_all_day = none && seen_above;
    r.down_all_day = none && !seen_above;
    return r;
}

// See astronomy.h for this function's full contract.
astronomy_moon_phase_t astronomy_moon_phase(time_t t)
{
    double jd = julian_day((double)t);
    double ml, mb, p;
    moon_ecliptic(jd, &ml, &mb, &p);
    double e = norm360(ml - sun_longitude(jd));
    astronomy_moon_phase_t phase = {
        .elongation = e,
        .illumination = (1 - cos(e * DEG)) / 2,
        .name = PHASE_NAMES[(int)(norm360(e + 22.5) / 45.0) % 8],
        .waxing = e < 180,
    };
    return phase;
}

// Signed distance from the target elongation, degrees in [-180, 180).
static double phase_offset(double t, double target)
{
    return norm360(astronomy_moon_phase((time_t)t).elongation - target + 180) - 180;
}

// See astronomy.h for this function's full contract.
time_t astronomy_next_phase(time_t after, double target_elongation)
{
    const double step = 6 * 3600.0;
    double t0 = (double)after;
    double o0 = phase_offset(t0, target_elongation);
    for (int i = 0; i < (int)(35 * 86400 / step); i++) {
        double t1 = t0 + step;
        double o1 = phase_offset(t1, target_elongation);
        if (o0 < 0 && o1 >= 0) {
            for (int j = 0; j < 10; j++) {
                double mid = (t0 + t1) / 2;
                if (phase_offset(mid, target_elongation) < 0) t0 = mid; else t1 = mid;
            }
            return (time_t)((t0 + t1) / 2);
        }
        t0 = t1;
        o0 = o1;
    }
    return (time_t)t0;
}

// See astronomy.h for this function's full contract.
void astronomy_summary(double latitude, double longitude, time_t now, long utc_offset_s,
                       astronomy_day_summary_t *out)
{
    // Local midnight as a real timestamp: shift into local time, floor to
    // the day, shift back.
    long long local = (long long)now + utc_offset_s;
    long long day_start_local = local - (((local % 86400) + 86400) % 86400);
    double start = (double)(day_start_local - utc_offset_s);
    double end = start + 86400;
    out->sun = find_rise_set(BODY_SUN, latitude, longitude, start, end);
    out->moon = find_rise_set(BODY_MOON, latitude, longitude, start, end);
    out->has_day_length = true;
    if (out->sun.has_rise && out->sun.has_set && out->sun.set > out->sun.rise) {
        out->day_length_s = (long)(out->sun.set - out->sun.rise);
    } else if (out->sun.up_all_day) {
        out->day_length_s = 86400;
    } else if (out->sun.down_all_day) {
        out->day_length_s = 0;
    } else {
        out->has_day_length = false;
        out->day_length_s = 0;
    }
    out->phase = astronomy_moon_phase(now);
    out->next_full = astronomy_next_phase(now, 180);
    out->next_new = astronomy_next_phase(now, 0);
}
