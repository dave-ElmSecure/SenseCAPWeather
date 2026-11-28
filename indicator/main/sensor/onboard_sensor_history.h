#pragma once

#include <stddef.h>
#include <stdbool.h>
#include "esp_err.h"
#include "../net/sensecap_client.h" // sensecap_history_point_t

// Local, on-device rolling 24-hour history for the four onboard sensor
// readings (see sensor/onboard_sensor.h) — CO2, TVOC, indoor
// temperature, indoor humidity — sampled directly from
// onboard_sensor_get()'s live snapshot every 5 minutes (see
// app_main.c's refresh_timer_cb()), never fetched from any server.
// Requested directly: "maintain a local 24 hour history of measurements
// taken at 5 min intervals and present the graph when the appropriate
// tile is tapped just like the other tiles in the application."
//
// A structural parallel to net/history_cache.h's SenseCAP/Open-Meteo
// history cache — same "sample continuously in the background, read
// instantly on tap" shape, same sensecap_history_point_t point type,
// same bool-found/out_points/out_count get() contract, so
// ui/history_chart.c can treat both sources almost identically — but
// this module's data source is entirely local (no network I/O anywhere
// in it, no PSRAM-response-buffer concerns the way net/history_cache.h
// has), and it holds ONBOARD_HISTORY_MAX_POINTS (288) points per series
// rather than net/history_cache.h's HISTORY_CACHE_MAX_POINTS (96) —
// this module's 5-minute sample interval is finer than SenseCAP's own
// ~15-minute API resolution, so a 24h window needs more points to cover
// the same span.
//
// Deliberately has no dependency on ui/tile.h despite tracking the same
// four readings that module's onboard_sensor_kind_t enumerates — see
// this header's own layering (main/sensor/ sits below main/ui/ in this
// app's directory structure; ui/tile.c already depends on
// sensor/onboard_sensor.h, so the reverse dependency would invert that).
// This module's four sentinel measurement_id strings
// ("indoor_co2"/"indoor_tvoc"/"indoor_temp"/"indoor_humidity") are
// therefore its own private duplicate of ui/tile.c's ONBOARD_SENSOR_IDS
// array, not a shared constant — matches this app's established
// no-shared-constants-across-files convention (see e.g.
// ui/history_chart.c's own AIR_QUALITY_ID duplication).

// Number of points a rolling 24h series holds at a 5-minute sample
// interval: 24 * 60 / 5 = 288.
#define ONBOARD_HISTORY_MAX_POINTS 288

// Allocates this module's PSRAM-backed rolling-history storage — four
// series of ONBOARD_HISTORY_MAX_POINTS points each (~4.6KB/series,
// ~18.5KB total; PSRAM rather than a `static` array for the same
// scarce-internal-DRAM reasoning documented in indicator/README.md's
// "Fixed after first hardware test" bug 11, and matching
// net/history_cache.c's own identical choice). Must be called once,
// before onboard_sensor_history_sample()/_get() are ever called.
// Takes no arguments.
// Returns: ESP_OK on success. A failure (PSRAM exhausted) is non-fatal
// to the rest of the app — see app_main.c's call site — and simply
// leaves this module permanently reporting "no history yet" for every
// reading, the same degrade-gracefully approach net/history_cache.h's
// own init failure already uses.
esp_err_t onboard_sensor_history_init(void);

// Samples sensor/onboard_sensor.h's onboard_sensor_get() current
// snapshot and appends one point (per reading currently marked valid —
// see onboard_sensor_data_t's `_valid` fields) to that reading's rolling
// series, using time(NULL) as the point's timestamp. A reading not yet
// valid (no packet received from the RP2040 since boot) is simply
// skipped this cycle, not recorded as a zero/placeholder point — the
// same "don't record a value that isn't real" reasoning
// ui/tile.c's onboard-sensor tiles already apply to their own "no data
// yet" placeholder.
//
// Once a series reaches ONBOARD_HISTORY_MAX_POINTS, the oldest point is
// dropped to make room for the new one — a true rolling 24h window (at
// the 5-minute sample interval this is intended to be called on), never
// growing unbounded.
//
// Called on the same 5-minute cadence as the SenseCAP/Air Quality
// tiles' own refresh (see app_main.c's refresh_timer_cb() and
// start_dashboard_task()'s initial call right after the dashboard first
// comes up) — a deliberate choice to share one existing clock rather
// than run a second, independent timer, even though this module's own
// sampling involves no network I/O and has nothing functionally to do
// with that other refresh.
//
// Takes no arguments. Safe to call before onboard_sensor_history_init()
// has succeeded (a silent no-op in that case) or before any onboard
// sensor reading has ever gone valid (every reading is simply skipped
// that cycle).
// Returns: nothing (void).
void onboard_sensor_history_sample(void);

// Thread-safe read of one onboard reading's rolling history, ascending
// by time — same contract shape as net/history_cache.h's
// history_cache_get(), so ui/history_chart.c can treat both sources
// almost identically.
// measurement_id: one of this module's four sentinel ids
// ("indoor_co2"/"indoor_tvoc"/"indoor_temp"/"indoor_humidity" — must
// exactly match ui/tile.c's own ONBOARD_SENSOR_IDS strings); must not be
// NULL. Any other string (a real SenseCAP measurement_id, or
// AIR_QUALITY_ID) simply returns false — this module only ever holds
// data for its own four fixed series, unlike net/history_cache.h's
// dynamic per-measurement_id slots.
// out_points: caller-owned buffer the found points are copied into,
// ascending by time; must not be NULL if max_points > 0.
// max_points: capacity of out_points, in elements. If more points are
// cached than this, only the most recent max_points are copied (the
// oldest cached points for this call are silently dropped) — matches
// history_cache_get()'s own truncation behavior.
// out_count: pointer to a size_t the number of points actually copied
// is written into; must not be NULL. Written even when this function
// returns false (set to 0 in that case).
// Returns: true if measurement_id matched one of this module's four
// known onboard readings (regardless of whether it has any points
// cached yet — 0 cached points is not an error, same as
// history_cache_get()'s own "fetched, but nothing to show yet" case);
// false if measurement_id isn't one of the four this module tracks.
// Looks up the lowest and highest value in one onboard series' rolling
// 24-hour history — the onboard tiles' 24-hour low/high — without copying
// the points out (computed under this module's own lock).
// measurement_id: one of the four "indoor_..." sentinel ids; must not be
// NULL. Any other id just returns false.
// out_min / out_max: set to the series' minimum/maximum (raw unit) on a
// true return; left untouched otherwise; must not be NULL.
// Returns: true if the series exists and holds at least one point.
bool onboard_sensor_history_get_range(const char *measurement_id, double *out_min, double *out_max);

bool onboard_sensor_history_get(const char *measurement_id, sensecap_history_point_t *out_points, size_t max_points,
                                 size_t *out_count);
