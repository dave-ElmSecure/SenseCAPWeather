#pragma once

#include "lvgl.h"
#include "../net/sensecap_client.h"
#include "../net/air_quality_client.h"

// One reading's tile content — label, icon, formatted value — mirrors
// TileView.swift, minus per-user unit selection (see
// format/unit_conversion.h's doc comment: no on-device unit picker in
// v1, so values render in SenseCAP's own raw unit, same as this app's
// history_chart.h).
//
// Creates a tile as a child of `parent` (one lv_tileview page — see
// ui/dashboard_tileview.h) showing `reading`'s current value. Returns the
// created container object; the caller (dashboard_tileview.c) attaches
// its own LV_EVENT_CLICKED handler for "tap to see history" so this file
// stays focused on layout/content, not navigation.
lv_obj_t *tile_create(lv_obj_t *parent, const sensecap_reading_t *reading);

// Updates an existing tile's displayed value/timestamp in place (called
// on each 5-minute refresh — see app_main.c) rather than recreating it,
// to avoid a visible flicker/rebuild of the whole tileview every cycle.
void tile_update(lv_obj_t *tile, const sensecap_reading_t *reading);

// Same idea as tile_create()/tile_update(), for the Air Quality tile,
// which isn't a sensecap_reading_t (see net/air_quality_client.h) —
// mirrors AirQualityTileView.swift.
lv_obj_t *tile_create_air_quality(lv_obj_t *parent, const air_quality_reading_t *reading);
void tile_update_air_quality(lv_obj_t *tile, const air_quality_reading_t *reading);

// Returns the measurement_id a tile (from either constructor above) was
// created for — "air_quality" for the Air Quality tile, mirroring
// DashboardView.swift's SelectedTile.id. dashboard_tileview.c reads this
// on tap to know which reading history_chart.h should fetch/show.
const char *tile_measurement_id(lv_obj_t *tile);
