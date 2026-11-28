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
// The header's "-"/"+" buttons zoom the time axis (up to 32x, i.e. ~45
// minutes on screen); while zoomed the chart scrolls sideways by touch
// drag, and the Min/Max label above it covers only the stretch in view.
//
// This screen does no fetching/sampling of its own — history is kept
// continuously up to date in the background, either by
// net/history_cache.h's history_cache_refresh() (a real SenseCAP/Air
// Quality reading, a network fetch, on the dashboard's own 5-minute
// refresh cadence) or sensor/onboard_sensor_history.h's
// onboard_sensor_history_sample() (an onboard-sensor reading — CO2,
// TVOC, indoor temperature/humidity, see ui/tile.h's
// onboard_sensor_kind_t — a local sample, no network I/O, also on that
// same 5-minute cadence, see app_main.c's refresh_timer_cb()). Opening a
// chart (history_chart_show() below) just reads whatever the right
// source already has cached and displays it instantly, regardless of
// which one that is. Requested directly (network case): "Change the code
// so that history data is continuously fetched in the same way the
// tiles update. Tapping on a tile should display the latest fetched data
// without doing a new fetch." (This app previously fetched on demand,
// per tap, on its own dedicated FreeRTOS task — see git history for that
// design if it's ever worth reviving.) Requested directly (onboard-sensor
// case, added later): "maintain a local 24 hour history of measurements
// taken at 5 min intervals and present the graph when the appropriate
// tile is tapped just like the other tiles in the application."

// Creates and loads a new full-screen chart for `measurement_id` (a real
// SenseCAP measurement_id, the "air_quality" sentinel, or one of
// ui/tile.c's four onboard-sensor sentinels — see tile.h), showing the
// last 24 hours of whatever the appropriate source (net/history_cache.h
// or sensor/onboard_sensor_history.h — see this header's own top doc
// comment for which handles which) currently has cached for it. The
// screen's back button (top-left) returns to the dashboard tileview.
//
// measurement_id: NUL-terminated SenseCAP measurement_id string (e.g.
// "4097"), the "air_quality" sentinel, or one of the four
// "indoor_..." onboard-sensor sentinels; must not be NULL. Must be
// SENSECAP_MEASUREMENT_ID_MAX - 1 characters or fewer (longer values are
// truncated). Must be called from the LVGL task (it creates/loads LVGL
// objects directly, with no locking of its own) — dashboard_tileview.c's
// tile-tap handler, which runs inside an LVGL event callback, satisfies
// this.
// Returns: nothing (void) — the screen is created, loaded, and populated
// entirely synchronously (a single in-memory lookup, no network I/O
// either way), so this returns only once the chart is already showing
// whatever data was available. If the appropriate source has nothing
// cached yet for this measurement_id (e.g. the very first background
// refresh/sample hasn't happened since boot), the chart shows an empty
// plot and blank Y-axis labels rather than waiting or fetching on
// demand.
void history_chart_show(const char *measurement_id);
