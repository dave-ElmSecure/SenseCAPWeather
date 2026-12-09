#pragma once

#include "lvgl.h"
#include "../net/sensecap_client.h"
#include "../net/air_quality_client.h"
#include "../sensor/onboard_sensor.h"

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

// Which of the onboard sensor package's four surfaced readings a
// tile_create_onboard_sensor()/tile_update_onboard_sensor() call is for
// — see sensor/onboard_sensor.h's doc comment for the hardware/protocol
// behind these, and each onboard_sensor_data_t field's own doc comment
// for what each reading means/its typical range. Every tile using this
// enum is labeled with a leading "Indoor " in its title (see tile.c) to
// keep it visually distinct from any SenseCAP-reported cloud reading
// that happens to cover the same physical quantity — a real station can
// report its own "CO2" channel (measurement_id "4100" — see
// format/measurement.c), which is a completely different sensor/location
// from this device's own onboard one.
typedef enum {
    ONBOARD_SENSOR_CO2,         // ppm, from the onboard SCD41
    ONBOARD_SENSOR_TVOC,        // unitless VOC index, from the onboard TVOC sensor
    ONBOARD_SENSOR_TEMPERATURE, // °C raw (converted to the user's display unit — see tile.c), from the onboard SHT41
    ONBOARD_SENSOR_HUMIDITY,    // %RH, from the onboard SHT41
} onboard_sensor_kind_t;

// Creates one onboard-sensor tile (see onboard_sensor_kind_t above) —
// same visual shape as tile_create()/tile_create_air_quality() (a card
// with a title label and a value label), but sourced from
// sensor/onboard_sensor.h's local UART link instead of SenseCAP.
// dashboard_tileview.c attaches the same tap-to-history click handler
// to a card this function returns as every other tile gets — its chart
// is backed by sensor/onboard_sensor_history.h's local rolling 24h
// history (sampled every 5 minutes, not fetched from any server) rather
// than net/history_cache.h's network-fetched one; see
// ui/history_chart.c's own onboard-sentinel routing and
// indicator/README.md's "Onboard sensor tiles" section.
//
// parent: see tile_create()'s `parent` — same contract.
// kind: which of the four onboard readings this tile shows.
// value: the current reading (SCD41 ppm / VOC index / SHT41 °C or %RH,
// matching `kind` — see onboard_sensor_data_t's field docs); ignored
// (the tile shows its "no data yet" placeholder instead) when `valid` is
// false.
// valid: whether `value` is meaningful yet — pass the matching
// onboard_sensor_data_t `_valid` flag (see sensor/onboard_sensor.h)
// straight through; false before the RP2040 has sent this reading's
// first packet since boot.
// Returns: the newly-created tile container (see tile_create()'s return
// value for the same non-NULL-barring-OOM caveat).
lv_obj_t *tile_create_onboard_sensor(lv_obj_t *parent, onboard_sensor_kind_t kind, float value, bool valid);

// Updates an existing onboard-sensor tile's value label in place —
// called on every ui/dashboard_tileview.c refresh tick (independent of,
// and far more often than, the 5-minute SenseCAP refresh — see that
// file's doc comment), so this needs to be cheap: no LVGL object
// creation, just a label text rewrite, same as tile_update()'s own
// in-place-update reasoning.
// tile: an lv_obj_t* previously returned by tile_create_onboard_sensor()
// for the same `kind`; must not be NULL.
// kind: must match the `kind` this tile was originally created with
// (not checked or enforced) — determines how `value` is formatted/
// labeled.
// value: see tile_create_onboard_sensor()'s `value` — same contract.
// valid: see tile_create_onboard_sensor()'s `valid` — same contract.
// Returns: nothing (void).
void tile_update_onboard_sensor(lv_obj_t *tile, onboard_sensor_kind_t kind, float value, bool valid);

// Returns the measurement_id a tile (from any constructor above) was
// created for — "air_quality" for the Air Quality tile, or one of this
// file's "indoor_..." sentinels for an onboard-sensor tile (see
// onboard_sensor_kind_t above) — mirroring DashboardView.swift's
// SelectedTile.id. dashboard_tileview.c reads this on tap to know which
// reading history_chart.h should show — routed to
// sensor/onboard_sensor_history.h instead of net/history_cache.h for an
// onboard-sensor tile's id (see tile_create_onboard_sensor()'s doc
// comment).
//
// tile: an lv_obj_t* previously returned by any constructor in this
// file; must not be NULL, and must not have already been deleted (its
// per-tile state is freed on LV_EVENT_DELETE — see tile.c's
// tile_delete_cb()).
// Returns: a non-NULL, NUL-terminated string — a real SenseCAP
// measurement_id (e.g. "4097"), the literal "air_quality" sentinel, or
// one of the "indoor_..." sentinels above. Owned by the tile's own
// internal state; valid only until the tile itself is deleted.
const char *tile_measurement_id(lv_obj_t *tile);

// Returns the title text shown on a tile — its icon glyph, two spaces,
// and its name (e.g. LV_SYMBOL_UP "  Temperature"), exactly as drawn.
// Used by Settings → Tile Order (ui/tile_order_screen.h) for its rows.
// tile: a card returned by one of the tile_create*() functions; must not
// be NULL. Must be called from the LVGL task (or with display_lvgl_lock()
// held).
// Returns: a NUL-terminated string owned by the tile's title label —
// valid only until that tile is deleted or its title changes, so callers
// that keep it must copy it.
const char *tile_title(lv_obj_t *tile);

// Returns the tile ID an onboard-sensor tile of `kind` will have (one of
// the "indoor_..." sentinels — see tile_measurement_id()), before any such
// tile is created — used by ui/dashboard_tileview.c to work out the tile
// order ahead of creating the tiles.
// kind: any onboard_sensor_kind_t value.
// Returns: a non-NULL, NUL-terminated static string constant.
const char *tile_onboard_sensor_id(onboard_sensor_kind_t kind);

// The Air Quality tile's ID — the "air_quality" sentinel
// tile_measurement_id() returns for it. Fixed; matches TileOrder's
// airQualityTileID on iOS/macOS/Windows.
#define TILE_AIR_QUALITY_ID "air_quality"

// The Air Quality tile's title (icon glyph + name, in the UI's language —
// see format/i18n.h), as drawn on the tile and listed on Settings → Tile
// Order.
// Returns: a non-NULL, NUL-terminated string in a static buffer, rebuilt
// on every call; UI task only.
const char *tile_air_quality_title(void);

// Title text (icon glyph + label) for one onboard_sensor_kind_t — what
// tile_create_onboard_sensor() draws, and what Settings → Tile Order lists
// for a hidden onboard tile (which has no card to read its title from).
// Every label starts with "Indoor " — see onboard_sensor_kind_t's doc
// comment for why that prefix matters.
// The label is in the UI's language (format/i18n.h); the "Indoor " prefix
// rule above is about the English source text.
// kind: which onboard reading to title; any onboard_sensor_kind_t value.
// Returns: a non-NULL, NUL-terminated string in a static buffer (one per
// kind), rebuilt on every call; UI task only.
const char *tile_onboard_sensor_title(onboard_sensor_kind_t kind);

// Sets (or clears) the Temperature tile's "Feels like …" line and
// redraws its secondary lines. Called by ui/dashboard_tileview.c right
// after creating the "4097" tile, with the value it computed from the
// latest temperature/humidity/wind readings (format/feels_like.h).
// tile: a card returned by tile_create(); must not be NULL. Must be
// called from the LVGL task (or with display_lvgl_lock() held).
// has_feels_like: false to show no feels-like line.
// feels_like_c: the feels-like temperature, °C; ignored unless
// has_feels_like.
// Returns: nothing (void).
void tile_set_feels_like(lv_obj_t *tile, bool has_feels_like, double feels_like_c);

// Re-reads this tile's 24-hour low/high from the right history source
// (sensor/onboard_sensor_history.h for an onboard tile, otherwise
// net/history_cache.h — the same data its chart plots) and redraws the
// secondary lines under its value: the low/high line (left off when
// there's no cached history yet, and always for Wind Direction ("4104"),
// whose numeric min/max is meaningless), the 3-hour trend for Air
// Temperature/Barometric Pressure (format/trend.h, from the same cached
// history), and the feels-like line set by tile_set_feels_like(). Called by every tile_update*() function, and by
// dashboard_tileview_refresh_extremes() right after each history refresh.
// tile: a card returned by one of the tile_create*() functions; must not
// be NULL. Must be called from the LVGL task (or with display_lvgl_lock()
// held).
// Returns: nothing (void).
void tile_refresh_extremes(lv_obj_t *tile);
