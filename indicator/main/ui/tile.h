#pragma once

#include "lvgl.h"
#include "../net/sensecap_client.h"
#include "../net/air_quality_client.h"

// One reading's tile content — label, icon, formatted value — mirrors
// TileView.swift. Values are converted into the user's currently-selected
// display unit (Temperature/Pressure/Wind Speed only — see
// format/unit_preferences.h and ui/settings_screen.h); every other
// measurement renders in SenseCAP's own raw unit, same as this app's
// history_chart.h.
//
// Creates a tile as a child of `parent` (one lv_tileview page — see
// ui/dashboard_tileview.h) showing `reading`'s current value. Returns the
// created container object; the caller (dashboard_tileview.c) attaches
// its own LV_EVENT_CLICKED handler for "tap to see history" so this file
// stays focused on layout/content, not navigation.
//
// parent: the lv_tileview page (or other LVGL container) this tile
// becomes a child of; must not be NULL and must be a valid, already-
// created LVGL object.
// reading: the reading to display; must not be NULL. Its fields are
// copied/formatted into the new tile's labels immediately — the pointer
// itself need not remain valid after this call returns.
// Returns: the newly-created tile container (non-NULL barring LVGL's own
// out-of-memory failure, which this codebase doesn't specially handle —
// consistent with how LVGL object creation is treated everywhere else in
// this app).
lv_obj_t *tile_create(lv_obj_t *parent, const sensecap_reading_t *reading);

// Updates an existing tile's displayed value/timestamp in place (called
// on each 5-minute refresh — see app_main.c) rather than recreating it,
// to avoid a visible flicker/rebuild of the whole tileview every cycle.
//
// tile: an lv_obj_t* previously returned by tile_create() — not
// tile_create_air_quality() (use tile_update_air_quality() for those
// instead; this function formats its label text using
// sensecap_reading_t's unit/value fields, which don't apply to an Air
// Quality reading). Must not be NULL.
// reading: the new reading data to display; must not be NULL, and its
// measurement_id is expected to match the tile's original one (not
// checked or enforced).
// Returns: nothing (void).
void tile_update(lv_obj_t *tile, const sensecap_reading_t *reading);

// Same idea as tile_create()/tile_update(), for the Air Quality tile,
// which isn't a sensecap_reading_t (see net/air_quality_client.h) —
// mirrors AirQualityTileView.swift.
//
// parent: see tile_create()'s `parent` — same contract.
// reading: the Air Quality reading to display; must not be NULL.
// Returns: the newly-created tile container (see tile_create()'s return
// value for the same non-NULL-barring-OOM caveat).
lv_obj_t *tile_create_air_quality(lv_obj_t *parent, const air_quality_reading_t *reading);

// tile: an lv_obj_t* previously returned by tile_create_air_quality();
// must not be NULL.
// reading: the new Air Quality reading data to display; must not be
// NULL.
// Returns: nothing (void).
void tile_update_air_quality(lv_obj_t *tile, const air_quality_reading_t *reading);

// Returns the measurement_id a tile (from either constructor above) was
// created for — "air_quality" for the Air Quality tile, mirroring
// DashboardView.swift's SelectedTile.id. dashboard_tileview.c reads this
// on tap to know which reading history_chart.h should fetch/show.
//
// tile: an lv_obj_t* previously returned by tile_create() or
// tile_create_air_quality(); must not be NULL, and must not have already
// been deleted (its per-tile state is freed on LV_EVENT_DELETE — see
// tile.c's tile_delete_cb()).
// Returns: a non-NULL, NUL-terminated string — either a real SenseCAP
// measurement_id (e.g. "4097") or the literal "air_quality" sentinel.
// Owned by the tile's own internal state; valid only until the tile
// itself is deleted.
const char *tile_measurement_id(lv_obj_t *tile);
