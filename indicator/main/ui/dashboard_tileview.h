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
lv_obj_t *dashboard_tileview_create(void);

// Rebuilds every page from a fresh set of readings (called on each
// 5-minute refresh and once after the first successful fetch — see
// app_main.c). v1 simply clears and recreates all pages rather than
// diffing/reusing them in place; a visible page position reset on refresh
// is an acceptable rough edge for now (a future pass could track which
// page the user is on and restore it after rebuilding, the way
// DashboardView.swift's SwiftUI diffing does implicitly).
void dashboard_tileview_update(lv_obj_t *tileview, const sensecap_reading_t *readings, size_t reading_count,
                                const air_quality_reading_t *air_quality, bool has_air_quality);
