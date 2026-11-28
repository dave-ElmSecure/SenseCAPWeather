#pragma once

#include <stdbool.h>
#include <stddef.h>
#include "esp_err.h"

// The user's own dashboard tile order, set on Settings → Tile Order
// (ui/tile_order_screen.h) and remembered across reboots in the "nvs" flash
// partition — the Indicator's counterpart to TileOrder.swift/TileOrder.cs on
// iOS/macOS/Windows, with the same rules:
//
// - The order is a list of tile IDs: a SenseCAP measurement_id, the
//   "air_quality" sentinel (TILE_AIR_QUALITY_ID), or one of the onboard
//   sensors' "indoor_..." sentinels (see ui/tile.h's tile_measurement_id()).
// - Tiles are shown in that list's order; any tile missing from it (nothing
//   saved yet, after Reset, or a measurement the station started reporting
//   later) goes after every listed one, in the default order.
// - Saving a rearrangement keeps saved IDs for tiles not on the dashboard at
//   the moment, so a tile that's briefly missing (e.g. Air Quality while
//   Open-Meteo is down) comes back in its chosen place.
//
// Stored in NVS as the IDs joined by commas (no ID contains a comma). This
// order is the Indicator's own; it isn't synced with the iPhone app's.
//
// Threading: tile_order_store_init() runs once at boot before the UI
// starts; every other function is called only from the LVGL task (or with
// display_lvgl_lock() held), which serializes them — no lock of its own.

// Most tile IDs the saved order holds. Meaning/range: enough for every
// SenseCAP reading the dashboard caches (its MAX_CACHED_READINGS, 64), plus
// Air Quality and the four onboard tiles, with a little headroom. IDs past
// this many are not saved (they just fall back to the default order).
#define TILE_ORDER_MAX_IDS 72

// Loads the saved order from NVS into memory. Must be called once at boot,
// after nvs_flash_init() and before the dashboard is first built.
// Takes no arguments.
// Returns: ESP_OK always — nothing saved yet, or an NVS read failure, just
// means "no custom order" (the default order is used).
esp_err_t tile_order_store_init(void);

// Looks up a tile's position in the saved order.
// tile_id: NUL-terminated tile ID; must not be NULL.
// Returns: its 0-based index in the saved order, or -1 if it isn't in it.
int tile_order_saved_index(const char *tile_id);

// Whether a custom order is saved (false until the user first moves a
// tile, and again after tile_order_reset()).
// Takes no arguments.
// Returns: true if the saved order has at least one ID.
bool tile_order_has_custom(void);

// Saves the order after the user rearranges the tiles: `ids` (the tiles
// as now arranged on screen), followed by any previously saved IDs not in
// `ids`, in their saved order. Updates memory and NVS.
// ids: array of `count` NUL-terminated tile IDs; must not be NULL unless
// count is 0. Each is copied, so callers keep ownership.
// count: number of IDs in `ids`; any value (only the first
// TILE_ORDER_MAX_IDS of the merged order are kept).
// Returns: ESP_OK on success, or the NVS error if writing failed (the
// in-memory order is updated either way, so the dashboard still reflects
// the change until reboot).
esp_err_t tile_order_save_displayed(const char *const *ids, size_t count);

// Clears the custom order and the hidden-tiles list (memory and NVS),
// going back to the default order with every tile shown.
// Takes no arguments.
// Returns: ESP_OK on success (including when nothing was saved), or the
// first NVS error if erasing failed.
esp_err_t tile_order_reset(void);

// Whether a tile is switched off on Settings → Tile Order. A hidden tile
// keeps its place in the saved order, so showing it again puts it back
// where it was.
// tile_id: NUL-terminated tile ID; must not be NULL.
// Returns: true if it's in the hidden list.
bool tile_order_is_hidden(const char *tile_id);

// Whether any tile is hidden (enables the Tile Order screen's Reset).
// Takes no arguments.
// Returns: true if the hidden list is non-empty.
bool tile_order_has_hidden(void);

// Hides or shows one tile, saving the hidden list at once (NVS key
// "hidden" in this store's namespace, comma-joined like the order).
// tile_id: NUL-terminated tile ID; must not be NULL, and shorter than
// SENSECAP_MEASUREMENT_ID_MAX.
// hidden: true to hide it, false to show it.
// Returns: ESP_OK on success, ESP_ERR_INVALID_ARG for an over-long ID, or
// the NVS error if writing failed (memory is updated either way).
esp_err_t tile_order_set_hidden(const char *tile_id, bool hidden);
