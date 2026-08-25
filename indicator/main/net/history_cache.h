#pragma once

#include <stddef.h>
#include <stdbool.h>
#include "esp_err.h"
#include "sensecap_client.h"

// Background cache of each tile's 24h history — decouples "the network
// fetch that gets this data" from "the tap that wants to show it."
// Refreshed on the same 5-minute cadence as the dashboard's own
// latest-reading tiles (see app_main.c's refresh_task(), which calls
// history_cache_refresh() right after updating the tiles), rather than
// on-demand per tap the way this app originally worked — requested
// directly: "Change the code so that history data is continuously
// fetched in the same way the tiles update. Tapping on a tile should
// display the latest fetched data without doing a new fetch." Tapping a
// tile (ui/history_chart.c's history_chart_show()) now just reads
// whatever's already here — no network call happens on tap at all.

// Number of history points cached per measurement_id — matches
// MAX_CHART_POINTS in ui/history_chart.c (the chart's own plotting
// resolution): there is no reason to cache more points than the chart
// will ever display. Fixed at 96; not user-configurable. A fetch that
// would return more points than this has the excess dropped, same as
// sensecap_client_fetch_history()'s/air_quality_client_fetch_history()'s
// own max_points parameter already does.
#define HISTORY_CACHE_MAX_POINTS 96

// Number of distinct measurement_ids (including the "air_quality"
// sentinel — see ui/tile.h) this cache can hold at once. Meaning/range:
// a real device reports well under 32 channels (app_main.c's
// MAX_READINGS) in practice; 40 leaves headroom for that plus the Air
// Quality sentinel without being wastefully large. A measurement_id
// beyond this capacity once every slot is already in use for a
// different id is silently not cached (history_cache_refresh() logs a
// warning and skips it) rather than treated as a fatal error.
#define HISTORY_CACHE_CAPACITY 40

// Must be called once at boot, before any other function in this file —
// allocates the cache's backing storage from PSRAM (see
// net/sensecap_client.c's RESPONSE_BUF_SIZE doc comment for why: a
// `static` array this size — HISTORY_CACHE_CAPACITY *
// HISTORY_CACHE_MAX_POINTS history points, tens of KB — landing in
// scarce internal DRAM would risk starving mbedTLS's own TLS buffers,
// the same class of bug already fixed once in this app).
// Takes no arguments.
// Returns: ESP_OK on success, or ESP_ERR_NO_MEM if the PSRAM allocation
// (or its guarding mutex) failed — in which case every
// history_cache_get() call reports no cached data, and
// history_cache_refresh() logs a warning and does nothing, for the rest
// of this boot.
esp_err_t history_cache_init(void);

// Fetches and caches 24h history for every measurement_id in `readings`,
// plus Air Quality (under the "air_quality" sentinel key — see
// ui/tile.h) if `has_position` is true. Called once per dashboard
// refresh cycle (see app_main.c's refresh_task()), always on that
// function's own background FreeRTOS task — never on lvgl_task, and
// never blocking any UI interaction, since this function only touches
// this file's own cache storage (guarded by an internal mutex), never
// an LVGL object.
//
// creds: pointer to this device's saved SenseCAP credentials; must not
// be NULL, and its device_eui field must already be populated.
// readings: array of the dashboard's current readings, whose
// measurement_ids determine what gets fetched; must not be NULL if
// reading_count > 0.
// reading_count: number of valid entries in `readings`. Valid range:
// [0, HISTORY_CACHE_CAPACITY - 1] (leaving at least one slot free for
// the Air Quality entry) — a real device reports far fewer than this in
// practice; any excess beyond available cache slots is skipped (logged)
// rather than treated as an error.
// has_position: whether the station has a registered SenseCAP position
// on file; when false, the Air Quality entry is left untouched (neither
// fetched nor cleared) rather than fetched with meaningless coordinates.
// latitude: degrees, valid range [-90, 90]; only read when has_position
// is true.
// longitude: degrees, valid range [-180, 180]; only read when
// has_position is true.
//
// Returns: nothing (void). A fetch failure for one measurement_id is
// logged and leaves that entry's previously cached value (if any) in
// place rather than clearing it — a transient failure this cycle
// shouldn't blank a chart that had real data a moment ago; the next
// successful refresh updates it.
void history_cache_refresh(const sensecap_credentials_t *creds, const sensecap_reading_t *readings,
                            size_t reading_count, bool has_position, double latitude, double longitude);

// Looks up the most recently cached history for `measurement_id`,
// copying up to `max_points` points into `out_points`.
//
// measurement_id: NUL-terminated measurement_id string (or the
// "air_quality" sentinel); must not be NULL.
// out_points: caller-owned array to fill with up to max_points entries,
// ascending by time (the order sensecap_client_fetch_history()/
// air_quality_client_fetch_history() already produce); must not be
// NULL, and must have room for at least max_points elements.
// max_points: capacity of out_points, in elements. Any value >= 0 is
// accepted; points beyond this count (and beyond
// HISTORY_CACHE_MAX_POINTS, whichever is smaller) are not copied.
// out_count: pointer to a size_t the number of points actually copied
// is written into; must not be NULL. Set to 0 before any possibility of
// a "not found" return, so callers can safely read *out_count even when
// this returns false.
//
// Returns: true if `measurement_id` has ever been successfully fetched
// (there is real, if possibly several-minutes-stale, data in
// *out_points/*out_count — including the legitimate case where the
// station simply has no data points in its most recent fetch, i.e.
// *out_count == 0), or false if it has never been fetched at all yet
// (e.g. the very first refresh cycle hasn't completed since boot) — in
// the false case, *out_count is set to 0 and *out_points is left
// untouched.
bool history_cache_get(const char *measurement_id, sensecap_history_point_t *out_points, size_t max_points,
                        size_t *out_count);
