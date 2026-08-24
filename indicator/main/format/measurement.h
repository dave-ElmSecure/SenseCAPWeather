#pragma once

// Label/unit metadata for SenseCAP measurement_ids — mirrors
// ios/WeatherStation/Models/Measurement.swift's MeasurementInfo /
// apache/cgi-bin/_measurements.py. Uses LVGL built-in symbols
// (LV_SYMBOL_*) where a reasonable match exists instead of iOS's SF
// Symbols; measurements with no good built-in match fall back to
// LV_SYMBOL_LIST, same idea as iOS falling back to a generic default.

typedef struct {
    const char *measurement_id;
    const char *label;
    // SenseCAP's own unit string for this measurement (e.g. "\xC2\xB0""C").
    // Only used as-is for measurement_ids ReadingFormatter-equivalent code
    // doesn't override with a user-selected unit (see unit_conversion.h).
    const char *unit;
    // An LVGL LV_SYMBOL_* constant name is resolved by the UI layer, not
    // stored here as a string — see measurement_lv_symbol() in the .c file.
} measurement_info_t;

// Looks up display metadata for a measurement_id. Never returns NULL: an
// unrecognized id gets a generic fallback (label = "Measurement <id>",
// unit = ""), same as MeasurementInfo.info(for:)'s default case.
//
// The returned pointer is either into static storage (known ids) or into
// a thread-local scratch buffer (the fallback case) — treat it as valid
// only until the next call from the same task.
const measurement_info_t *measurement_info_for(const char *measurement_id);

// Tile display order — mirrors MeasurementInfo.priority/sortKey. Lower
// return value sorts earlier. Ids not in the known priority list return
// INT_MAX (they sort after every known id, by measurement_id — matching
// sortKey's "anything unlisted sorts after these" fallback is left to the
// caller, since plain numeric/string measurement_id comparison is enough
// there).
int measurement_priority_rank(const char *measurement_id);

// Returns the LV_SYMBOL_* string constant to show on this measurement's
// tile (e.g. LV_SYMBOL_WARNING for UV Index) — a best-effort mapping from
// Measurement.swift's SF Symbol choices onto LVGL's much smaller built-in
// glyph set. Never returns NULL.
const char *measurement_lv_symbol(const char *measurement_id);
