#pragma once

#include <stddef.h>
#include <stdbool.h>
#include "lvgl.h"
#include "../net/sensecap_client.h"
#include "../net/air_quality_client.h"

// The dashboard's lv_tileview — mirrors DashboardView.swift's tile grid,
// adapted to swipe-between-full-screen pages for this display's smaller
// size (see README.md's "Screen design"): one reading per page instead of
// a scrollable grid, tap a page to open its history chart
// (ui/history_chart.h). Readings are data-driven (whatever SenseCAP
// reports, ordered by format/measurement.h's measurement_priority_rank),
// not a fixed tile list — same as iOS.

// Creates the tileview as a new full-screen object (not yet loaded — call
// lv_scr_load() or let app_main.c do it as part of the boot sequence).
// Takes no arguments.
// Returns: the newly-created lv_tileview object (non-NULL barring LVGL's
// own out-of-memory failure). Has no pages/tiles yet — call
// dashboard_tileview_update() to populate it.
lv_obj_t *dashboard_tileview_create(void);

// Rebuilds every page from a fresh set of readings (called on each
// 5-minute refresh and once after the first successful fetch — see
// app_main.c). v1 simply clears and recreates all pages rather than
// diffing/reusing them in place; a visible page position reset on refresh
// is an acceptable rough edge for now (a future pass could track which
// page the user is on and restore it after rebuilding, the way
// DashboardView.swift's SwiftUI diffing does implicitly).
//
// tileview: the lv_tileview object previously returned by
// dashboard_tileview_create(); must not be NULL. Its existing children
// (from a previous call, if any) are deleted first.
// readings: array of readings to display, one tile each; must not be
// NULL if reading_count > 0. Order in this array doesn't matter — tiles
// are re-sorted internally by format/measurement.h's
// measurement_priority_rank().
// reading_count: number of valid entries in `readings`. Valid range:
// [0, 64] — indices beyond 64 are silently ignored (see this function's
// internal `order[64]` sort-index array); a real device is expected to
// report well under this many measurements.
// air_quality: pointer to the current Air Quality reading to show as an
// extra tile; may be NULL or point to unspecified data when
// has_air_quality is false (this function doesn't read through it in
// that case). Must not be NULL when has_air_quality is true.
// has_air_quality: whether to add an Air Quality tile after all the
// regular reading tiles (false when the station has no registered
// position on file — see app_main.c's start_dashboard_task()).
// Returns: nothing (void) — tiles are created directly as children of
// `tileview`. Must be called from the LVGL task, or with
// display_lvgl_lock() held (see board/display_init.h) — this function
// creates/deletes LVGL objects directly, with no locking of its own.
void dashboard_tileview_update(lv_obj_t *tileview, const sensecap_reading_t *readings, size_t reading_count,
                                const air_quality_reading_t *air_quality, bool has_air_quality);
