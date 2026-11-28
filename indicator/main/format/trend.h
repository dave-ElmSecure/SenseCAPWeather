#pragma once

// The 3-hour trend shown on the Air Temperature and Barometric Pressure
// tiles (e.g. "+1.2 hPa in 3h") — the Indicator's port of
// ios/SenseCAP_Weather/Models/Trend.swift. Three hours is the standard
// barometric "pressure tendency" window. Computed from the same cached
// 24-hour history the tiles' low/high line and charts already use
// (net/history_cache.h), so it costs no extra requests.
//
// Pure functions: no LVGL, no NVS, no network — safe to call from any task.

#include <stdbool.h>
#include <stddef.h>
#include "../net/sensecap_client.h"

// The trend window, in seconds: 3 hours. Fixed; not user-configurable.
#define TREND_WINDOW_SECONDS (3 * 3600)

// How far the reading used as the window's start may be from exactly
// TREND_WINDOW_SECONDS before the newest one, in seconds: 45 minutes, so a
// few missed ~5-minute reports don't hide the trend, but a gap of hours
// doesn't pass a 6-hour change off as a 3-hour one.
#define TREND_TOLERANCE_SECONDS (45 * 60)

// Whether a measurement gets a trend line — Air Temperature ("4097") and
// Barometric Pressure ("4101") only.
// measurement_id: NUL-terminated measurement_id; must not be NULL.
// Returns: true for "4097"/"4101", false otherwise.
bool trend_applies(const char *measurement_id);

// Works out the change over the last TREND_WINDOW_SECONDS from one
// measurement's history.
// points: the history, ascending by time (as net/history_cache.h returns
// it); may be NULL only when count is 0.
// count: number of points, any size.
// out_from: receives the value of the point closest to
// TREND_WINDOW_SECONDS before the newest one (raw unit); must not be NULL.
// out_to: receives the newest point's value (raw unit); must not be NULL.
// Returns: true if a start point within TREND_TOLERANCE_SECONDS of the
// mark exists (outputs set), false if not (too little history, or a gap —
// outputs untouched).
bool trend_compute(const sensecap_history_point_t *points, size_t count, double *out_from, double *out_to);

// Formats a trend for its tile, e.g. "+1.2 hPa in 3h" or "-0.04 inHg in 3h"
// — both ends converted to the user's display unit first (so a
// temperature change carries no +32 offset), two decimals for inHg and one
// otherwise, and no sign on a change that rounds to zero. ASCII '-' rather
// than a typographic minus: LVGL's built-in fonts have no U+2212 glyph.
// out: caller-owned buffer for the NUL-terminated text; must not be NULL.
// out_size: capacity of `out` in bytes; 32 is plenty.
// measurement_id: the trend's measurement ("4097"/"4101"); must not be NULL.
// from, to: the trend's two values, raw unit.
// fallback_unit: the raw unit, used when no conversion applies; must not
// be NULL.
// Returns: nothing (void).
void trend_format(char *out, size_t out_size, const char *measurement_id, double from, double to,
                  const char *fallback_unit);
