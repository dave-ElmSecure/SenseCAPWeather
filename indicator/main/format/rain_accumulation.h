#pragma once

#include <stddef.h>
#include <time.h>
#include "../net/sensecap_client.h"

// Turns SenseCAP's Rain Accumulation measurement ("4213") — a running
// total *since the station was last reset*, not scoped to any particular
// window — into the two forms this app actually displays: a rolling
// 24-hour total for the dashboard tile, and a trailing-window series for
// the history chart.
//
// Same idea, and the same per-reading delta rule, as
// apache/cgi-bin/_weather_readings.py's rolling_rain_total_mm()/
// rain_trailing_totals() and the ios/macos/windows apps'
// RainAccumulation.rollingTotal()/trailingTotals() — reimplemented here
// in C rather than shared, per this repo's usual "duplicate rather than
// share" approach between platform targets (see the root CLAUDE.md's
// "Architecture").
//
// Both functions are pure: they read only their arguments and write only
// their output parameters, touch no cache/network/LVGL state, and so can
// be called from any task.

// SenseCAP's measurement_id for Rain Accumulation, as a NUL-terminated
// string. Fixed; matches format/measurement.c's own table entry and the
// other platforms' RainAccumulation.measurementID.
#define RAIN_ACCUMULATION_MEASUREMENT_ID "4213"

// Width of the window both displayed forms cover, in seconds: 24 hours.
// The tile shows the rain that fell in the trailing 24 hours, and each
// chart point shows the rain that fell in the 24 hours ending at that
// point — so the chart's newest point is the same figure the tile shows.
// Fixed at 24 * 3600 = 86400; not user-configurable.
#define RAIN_TRAILING_WINDOW_SECONDS (24L * 3600L)

// Sums the rain that fell across an ascending series of raw Rain
// Accumulation readings — what the dashboard tile displays in place of
// SenseCAP's own since-reset figure.
//
// Sums only the (non-negative) increase between each consecutive pair of
// readings. If the raw counter is ever found to be *lower* than the
// reading before it, the station's own counter was reset independently
// (a reboot or a manual reset) sometime in between — there's no way to
// know how much rain fell in the gap right around that reset, so the
// whole post-reset reading is counted as new rain rather than lost
// (best-effort, the same caveat every other platform's copy carries).
//
// points_ascending: raw "4213" history points, in SenseCAP's own unit
// (mm), sorted ascending by time — i.e. exactly what
// sensecap_client_fetch_history() returns. Must not be NULL if count > 0.
// count: number of valid entries in points_ascending. Valid range: [0,
// SIZE_MAX]; 0 or 1 means there is no delta to compute yet.
// Returns: total rain across the series, in millimeters, always >= 0.0 —
// including for a series of fewer than two points.
double rain_rolling_total(const sensecap_history_point_t *points_ascending, size_t count);

// Re-expresses an ascending series of raw Rain Accumulation readings as a
// *trailing-window* rainfall series: each output point's value is the
// rain that fell in the window_seconds ending at that point's own time.
//
// Exists because charting the raw "4213" series the way every other
// measurement is charted draws a line that only ever climbs, at a
// magnitude and baseline unrelated to the rain figure on the tile the
// chart was opened from. Plotted this way, every point answers the same
// question the tile does, just asked at that point's own moment rather
// than at "now", and the newest point equals the tile's own figure.
//
// Each point's total is computed against a reset-safe running cumulative
// (the same delta rule as rain_rolling_total() above, station resets
// included) rather than by subtracting two raw readings — a raw
// subtraction across a reset would report *negative* rainfall. Each
// window baselines on the first reading *inside* it, the same convention
// rain_rolling_total() effectively uses, which is what keeps the newest
// point equal to the tile.
//
// points_ascending is expected to reach a full window_seconds back
// *before* display_start, so that even the first returned point has a
// complete window behind it — that's why net/history_cache.c fetches this
// measurement with a lead-in. Where that lead-in isn't available anyway
// (a station newer than the window, say), the total is computed from
// whatever history there is, which under-reports rather than counting the
// raw since-reset counter as rainfall.
//
// points_ascending: raw "4213" history points (mm), ascending by time;
// must not be NULL if count > 0.
// count: number of valid entries in points_ascending. Valid range: [0,
// SIZE_MAX].
// display_start: seconds since epoch (UTC); points earlier than this are
// used only as lead-in for later points' windows and are not returned.
// window_seconds: width of the trailing window each point covers; must be
// > 0 (callers pass RAIN_TRAILING_WINDOW_SECONDS).
// out_points: caller-owned array the results are written to; must not be
// NULL, and must have room for max_points entries.
// max_points: capacity of out_points, in entries. Valid range: [0,
// SIZE_MAX]. If more input points qualify than this, the *oldest*
// qualifying points are dropped, keeping the most recent max_points —
// matching what the chart would show anyway.
// out_cumulative: optional caller-owned array (NULL to skip it) with room
// for max_points entries, filled in parallel to out_points (entry i
// belongs to out_points[i]) with the reset-safe running rain total, in
// mm, at that point — non-decreasing, >= 0.0, measured from the first
// input point (lead-in included). Only differences between its entries
// mean anything: out_cumulative[j] - out_cumulative[i] (i <= j) is the
// rain that fell between those two output points — the same figure
// rain_rolling_total() gives over the raw readings from i to j. That is
// what lets ui/history_chart.c show the rain total for whatever stretch
// is on screen as the user zooms; the overlapping trailing-window values
// in out_points can't be combined to give it.
// out_count: set to the number of entries written to out_points (and to
// out_cumulative, if given); must not be NULL. Always <= max_points.
// Returns: nothing (void).
void rain_trailing_totals(const sensecap_history_point_t *points_ascending, size_t count,
                          time_t display_start, long window_seconds,
                          sensecap_history_point_t *out_points, double *out_cumulative, size_t max_points,
                          size_t *out_count);
