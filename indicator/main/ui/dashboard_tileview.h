#pragma once

#include <stddef.h>
#include <stdbool.h>
#include "lvgl.h"
#include "../net/sensecap_client.h"
#include "../net/air_quality_client.h"
#include "station_cards.h"

// The dashboard's lv_tileview — mirrors DashboardView.swift's tile grid,
// adapted to swipe-between-full-screen pages for this display's smaller
// size (see README.md's "Screen design"): one reading per page instead of
// a scrollable grid, tap a page to open its history chart
// (ui/history_chart.h). Readings are data-driven (whatever SenseCAP
// reports, ordered by format/measurement.h's measurement_priority_rank),
// not a fixed tile list — same as iOS. A small settings-gear button
// floats over the tileview's top-right corner (see ui/settings_screen.h),
// and a date/time label floats over its top-left corner (24-hour time,
// no seconds; mm/dd/yy date — requested directly, see
// update_datetime_label()'s doc comment in the .c file) — this module
// owns both overlays, since they live on the same root screen object and
// must survive dashboard_tileview_update()'s tile rebuilds, which this
// module also owns.

// Creates the dashboard's root screen object — a full-screen container
// holding the swipeable tileview plus the floating settings button and
// date/time label — and returns it (not yet loaded — call lv_scr_load()
// or let app_main.c do it as part of the boot sequence). The returned
// object is what app_main.c should treat as "the dashboard screen"; the
// tileview itself
// is this module's own internal state (not exposed), reached only
// through dashboard_tileview_update()/dashboard_tileview_refresh_display()
// below.
// Takes no arguments.
// Returns: the newly-created root screen object (non-NULL barring
// LVGL's own out-of-memory failure). Has no reading tiles yet — call
// dashboard_tileview_update() to populate it.
lv_obj_t *dashboard_tileview_create(void);

// Rebuilds every page from a fresh set of readings (called on each
// 5-minute refresh and once after the first successful fetch — see
// app_main.c), and remembers this data (measurement_id array, air
// quality reading) so a later dashboard_tileview_refresh_display() call
// can redraw the same tiles without needing a fresh fetch. v1 simply
// clears and recreates all pages rather than diffing/reusing them in
// place; a visible page position reset on refresh is an acceptable rough
// edge for now (a future pass could track which page the user is on and
// restore it after rebuilding, the way DashboardView.swift's SwiftUI
// diffing does implicitly).
//
// readings: array of readings to display, one tile each; must not be
// NULL if reading_count > 0. Order in this array doesn't matter — tiles
// are re-sorted internally by format/measurement.h's
// measurement_priority_rank().
// reading_count: number of valid entries in `readings`. Valid range:
// [0, 64] — indices beyond 64 are silently ignored (see this function's
// internal `order[64]` sort-index array and reading cache, both sized
// 64); a real device is expected to report well under this many
// measurements.
// air_quality: pointer to the current Air Quality reading to show as an
// extra tile; may be NULL or point to unspecified data when
// has_air_quality is false (this function doesn't read through it in
// that case). Must not be NULL when has_air_quality is true.
// has_air_quality: whether to add an Air Quality tile after all the
// regular reading tiles (false when the station has no registered
// position on file — see app_main.c's start_dashboard_task()).
// Returns: nothing (void) — tiles are created directly as children of
// this module's internal tileview object. Must be called from the LVGL
// task, or with display_lvgl_lock() held (see board/display_init.h) —
// this function creates/deletes LVGL objects directly, with no locking
// of its own.
void dashboard_tileview_update(const sensecap_reading_t *readings, size_t reading_count,
                                const air_quality_reading_t *air_quality, bool has_air_quality);

// Redraws the dashboard's tiles from the data most recently passed to
// dashboard_tileview_update() — without a new SenseCAP/Open-Meteo fetch
// — so a change made on ui/settings_screen.h's Units page (a display
// unit selection) is reflected as soon as the user returns to the
// dashboard, rather than waiting for the next 5-minute refresh.
// Takes no arguments. Safe to call before any dashboard_tileview_update()
// call has ever happened (e.g. Settings opened during the brief window
// before the first successful fetch) — it just redraws zero tiles in
// that case, since there's no cached data yet.
// Returns: nothing (void). Same threading requirement as
// dashboard_tileview_update() above (LVGL task, or display_lvgl_lock()
// held) — ui/settings_screen.c's button handlers, which run inside an
// LVGL event callback, satisfy this.
void dashboard_tileview_refresh_display(void);

// Redraws every tile's 24-hour low/high line from the current history
// caches, without rebuilding the grid — called by app_main.c's
// refresh_task() right after history_cache_refresh(), since the tiles are
// (re)built just *before* that refresh and would otherwise show the
// previous cycle's low/high for five minutes.
// Takes no arguments. Returns: nothing (void). Must be called from the
// LVGL task or with display_lvgl_lock() held.
void dashboard_tileview_refresh_extremes(void);

// Number of tiles the dashboard has (as of its last rebuild) — shown and
// hidden alike — for Settings → Tile Order's list. Takes no arguments.
// Must be called from the LVGL task (or with display_lvgl_lock() held).
// Returns: the tile count, in [0, MAX_CACHED_READINGS + 5].
size_t dashboard_tileview_tile_count(void);

// The ID of the dashboard's `index`-th tile in display order, hidden
// tiles included (see ui/tile.h's tile_measurement_id()). Same threading
// rule as dashboard_tileview_tile_count().
// index: 0-based position; valid range [0, tile count).
// Returns: a NUL-terminated string owned by the dashboard (copy it if
// keeping it past the next rebuild), or NULL if `index` is out of range.
const char *dashboard_tileview_tile_id(size_t index);

// The title (icon glyph + name) of the dashboard's `index`-th tile in
// display order (see ui/tile.h's tile_title()). Same threading and
// ownership rules as dashboard_tileview_tile_id().
// index: 0-based display position; valid range [0, tile count).
// Returns: the title string, or NULL if `index` is out of range.
const char *dashboard_tileview_tile_title(size_t index);

// Whether the dashboard's `index`-th tile is switched off (and so not
// drawn) — see storage/tile_order_store.h's tile_order_is_hidden(). Same
// threading rule as dashboard_tileview_tile_count().
// index: 0-based position; valid range [0, tile count).
// Returns: true if hidden; false if shown or `index` is out of range.
bool dashboard_tileview_tile_hidden(size_t index);

// Records the station's latest SenseCAP status (online/battery — see
// net/sensecap_client.h's sensecap_station_status_t) and refreshes the
// dashboard's warning banner. Called by app_main.c's refresh_task after
// each successful status fetch; a failed fetch just keeps the last one.
// status: the new status; must not be NULL (copied).
// Must be called from the LVGL task, or with display_lvgl_lock() held.
// Returns: nothing (void).
void dashboard_tileview_set_station_status(const sensecap_station_status_t *status);

// Looks up the dashboard's most recently cached Air Temperature reading
// (measurement_id "4097"), converted into the user's currently-selected
// display unit (see format/unit_preferences.h) — used by
// ui/idle_screen.h's inactivity screen.
// out_value: pointer to a double the converted temperature is written
// into; must not be NULL.
// out_unit: pointer to a `const char *` the display unit symbol is
// written into; must not be NULL. Points at one of
// format/unit_preferences.c's static string-literal unit symbols — valid
// indefinitely, safe to hold onto beyond this call.
// Returns: true if a temperature reading is currently cached (some
// dashboard_tileview_update() call has happened and the device reports
// measurement_id "4097" — true for essentially every real SenseCAP
// station), in which case *out_value/*out_unit are set; false if no such
// reading is cached yet (e.g. before the first successful fetch, or on a
// station that genuinely reports no Air Temperature channel), in which
// case *out_value/*out_unit are left untouched.
bool dashboard_tileview_get_temperature(double *out_value, const char **out_unit);

// Replaces the data behind the station-card pages (Sun & Moon, Derived,
// Records, Wind Rose — see ui/station_cards.h) and rebuilds the
// dashboard so they appear after the tile pages. Same threading
// requirement as dashboard_tileview_update() (LVGL task, or
// display_lvgl_lock() held).
// cards: the new data; must not be NULL (copied).
// Returns: nothing (void).
void dashboard_tileview_set_cards(const station_cards_data_t *cards);
