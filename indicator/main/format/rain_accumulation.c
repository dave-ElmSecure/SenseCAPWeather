#include "rain_accumulation.h"

// Rain that fell between two consecutive raw Rain Accumulation readings.
//
// The one place this file's station-reset rule lives, so
// rain_rolling_total() and rain_trailing_totals() can't drift apart: a
// reading *lower* than the one before it means the station's own counter
// was reset in between, and the whole post-reset reading is counted as
// new rain rather than being read as a negative amount.
//
// previous: the earlier reading's raw value (mm); any finite double.
// current: the later reading's raw value (mm); any finite double.
// Returns: millimeters of rain between the two readings, always >= 0.0.
static double delta_mm(double previous, double current)
{
    double delta = current >= previous ? current - previous : current;
    return delta > 0.0 ? delta : 0.0;
}

// See rain_accumulation.h for this function's full argument contract.
double rain_rolling_total(const sensecap_history_point_t *points_ascending, size_t count)
{
    double total = 0.0;
    for (size_t i = 1; i < count; i++) {
        total += delta_mm(points_ascending[i - 1].value, points_ascending[i].value);
    }
    return total > 0.0 ? total : 0.0;
}

// See rain_accumulation.h for this function's full argument contract.
void rain_trailing_totals(const sensecap_history_point_t *points_ascending, size_t count,
                          time_t display_start, long window_seconds,
                          sensecap_history_point_t *out_points, double *out_cumulative, size_t max_points,
                          size_t *out_count)
{
    *out_count = 0;

    // How many of the oldest qualifying points to drop, so that a series
    // with more qualifying points than out_points can hold keeps the most
    // recent ones (see this function's doc comment) rather than filling up
    // with the oldest and stopping.
    size_t qualifying = 0;
    for (size_t i = 0; i < count; i++) {
        if (points_ascending[i].time >= display_start) {
            qualifying++;
        }
    }
    size_t to_skip = qualifying > max_points ? qualifying - max_points : 0;

    // Two running cumulatives, both summing only non-negative deltas:
    // `total_here` through the current point i, and `total_window_start`
    // through `window_index`, the first reading inside i's own window.
    // window_index only ever moves forward (each point's window starts no
    // earlier than the previous point's did), so this stays a single pass
    // with no per-point search and — unlike the other platforms' copies —
    // no array of cumulative values to allocate, which matters more here
    // than it does on a phone or a PC.
    double total_here = 0.0;
    double total_window_start = 0.0;
    size_t window_index = 0;
    for (size_t i = 0; i < count; i++) {
        if (i > 0) {
            total_here += delta_mm(points_ascending[i - 1].value, points_ascending[i].value);
        }
        time_t window_start = points_ascending[i].time - (time_t)window_seconds;
        while (window_index < i && points_ascending[window_index].time < window_start) {
            window_index++;
            total_window_start +=
                delta_mm(points_ascending[window_index - 1].value, points_ascending[window_index].value);
        }
        if (points_ascending[i].time < display_start) {
            continue;
        }
        if (to_skip > 0) {
            to_skip--;
            continue;
        }
        if (*out_count >= max_points) {
            break;
        }
        double window_total = total_here - total_window_start;
        out_points[*out_count].time = points_ascending[i].time;
        out_points[*out_count].value = window_total > 0.0 ? window_total : 0.0;
        if (out_cumulative != NULL) {
            out_cumulative[*out_count] = total_here;
        }
        (*out_count)++;
    }
}
