#pragma once

// Full-screen line chart of the last 24 hours for one tile's history —
// mirrors HistoryChartView.swift, minus the smoothing curve and the
// 7d/30d range picker (see sensecap_client.h's fetch_history doc comment
// for why it was dropped). The Y-axis scale's labels (5 of them, real
// min-to-max value span) are converted into the user's currently-selected
// display unit, same as ui/tile.h's tiles — see format/unit_preferences.h
// and ui/settings_screen.h; every other measurement's axis renders in
// SenseCAP's/Open-Meteo's own raw unit. See history_chart.c's
// apply_points_to_chart() doc comment for how the labels are derived
// from the chart's internal 0-1000 normalized plot (which itself is
// unaffected by unit conversion — every conversion here is a linear
// scale/offset, so the normalized curve's shape is identical regardless
// of display unit). No X-axis (time) scale is shown, by design.
//
// This screen does no network fetching of its own — history is kept
// continuously up to date in the background by net/history_cache.h's
// history_cache_refresh(), called from app_main.c's refresh_task() on
// the same 5-minute cadence as the dashboard's own tiles. Opening a
// chart (history_chart_show() below) just reads whatever's already
// cached and displays it instantly. Requested directly: "Change the code
// so that history data is continuously fetched in the same way the
// tiles update. Tapping on a tile should display the latest fetched data
// without doing a new fetch." (This app previously fetched on demand,
// per tap, on its own dedicated FreeRTOS task — see git history for that
// design if it's ever worth reviving.)

// Creates and loads a new full-screen chart for `measurement_id` (a real
// SenseCAP measurement_id, or the "air_quality" sentinel — see tile.h),
// showing the last 24 hours of whatever net/history_cache.h currently
// has cached for it. The screen's back button (top-left) returns to the
// dashboard tileview.
//
// measurement_id: NUL-terminated SenseCAP measurement_id string (e.g.
// "4097") or the "air_quality" sentinel; must not be NULL. Must be
// SENSECAP_MEASUREMENT_ID_MAX - 1 characters or fewer (longer values are
// truncated). Must be called from the LVGL task (it creates/loads LVGL
// objects directly, with no locking of its own) — dashboard_tileview.c's
// tile-tap handler, which runs inside an LVGL event callback, satisfies
// this.
// Returns: nothing (void) — the screen is created, loaded, and populated
// entirely synchronously (a single in-memory cache lookup, no network
// I/O), so this returns only once the chart is already showing whatever
// data was available. If net/history_cache.h has nothing cached yet for
// this measurement_id (e.g. the very first background refresh hasn't
// completed since boot), the chart shows an empty plot and blank Y-axis
// labels rather than waiting or fetching on demand.
void history_chart_show(const char *measurement_id);
