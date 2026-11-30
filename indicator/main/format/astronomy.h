#pragma once

#include <stdbool.h>
#include <time.h>

// Sunrise/sunset, moonrise/moonset and moon phase for the station's
// position, computed on-device with the Astronomical Almanac's
// low-precision solar and lunar series (rise/set times within a minute or
// two). A C port of apache/cgi-bin/_astronomy.py and
// ios/SenseCAP_Weather/Models/Astronomy.swift; see those for the method.
// Pure maths — no LVGL, no ESP-IDF — so it's unit-testable on the host.

// One body's first rise and set within a local day.
typedef struct {
    // Real Unix timestamps of the rise/set; only meaningful when the
    // matching has_* flag is true.
    time_t rise;
    time_t set;
    bool has_rise;
    bool has_set;
    // When neither event happens: whether the body stays above
    // (up_all_day) or below (down_all_day) the horizon all day.
    bool up_all_day;
    bool down_all_day;
} astronomy_rise_set_t;

// The Moon's phase at a moment.
typedef struct {
    // Degrees [0, 360) east of the Sun: 0 new, 90 first quarter, 180 full.
    double elongation;
    // Fraction of the disc lit, [0, 1].
    double illumination;
    // One of the eight phase names (static string, never NULL).
    const char *name;
    // True while elongation < 180 (lit side on the right, northern view).
    bool waxing;
} astronomy_moon_phase_t;

// Everything the Sun & Moon card shows.
typedef struct {
    astronomy_rise_set_t sun;
    astronomy_rise_set_t moon;
    // Seconds of daylight: 86400 for polar day, 0 for polar night; only
    // meaningful when has_day_length is true (false if just one of
    // sunrise/sunset happens).
    long day_length_s;
    bool has_day_length;
    astronomy_moon_phase_t phase;
    // Real Unix timestamps of the next full and new moon after `now`.
    time_t next_full;
    time_t next_new;
} astronomy_day_summary_t;

// The Moon's phase at a moment.
// t: real Unix timestamp (UTC).
// Returns: the phase (see astronomy_moon_phase_t).
astronomy_moon_phase_t astronomy_moon_phase(time_t t);

// When the Moon next reaches an elongation after a moment (6-hour scan,
// then bisection; searches 35 days).
// after: real Unix timestamp to search from.
// target_elongation: 180 for full, 0 for new; any degrees in [0, 360).
// Returns: the moment, within about a minute.
time_t astronomy_next_phase(time_t after, double target_elongation);

// The full summary for the local day containing `now`.
// latitude: degrees north, [-90, 90].
// longitude: degrees east, [-180, 180].
// now: real Unix timestamp.
// utc_offset_s: seconds east of UTC defining the local day (e.g.
// local_time_utc_offset_seconds()).
// out: filled in; must not be NULL.
// Returns: nothing (void).
void astronomy_summary(double latitude, double longitude, time_t now, long utc_offset_s,
                       astronomy_day_summary_t *out);
