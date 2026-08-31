#pragma once

#include "../storage/unit_preferences_store.h"

// In-memory cache of the user's currently-selected display units, plus
// the measurement-id-aware logic that applies them to a raw reading —
// the on-device analog to iOS's UnitPreferences.swift (the cache) and
// ReadingFormatter's displayString/chartValue (the apply logic) in
// UnitConversion.swift, rolled into one file. This app has no
// SwiftUI-style `@AppStorage` to keep every read site automatically in
// sync, so something has to own the one live copy explicitly — this file
// does, and every tile/chart read goes through it (ui/tile.c,
// ui/history_chart.c) rather than reading storage/unit_preferences_store.h
// directly.

// Loads the saved (or default) preferences from
// storage/unit_preferences_store.h into this file's in-memory cache.
// Must be called once at boot, after nvs_flash_init() and
// unit_preferences_store_init(), before any tile/chart code calls
// unit_preferences_get()/unit_preferences_apply() — see app_main.c.
// Takes no arguments.
// Returns: nothing (void) — storage-layer failures aren't surfaced here
// since unit_preferences_store_load() always succeeds with at least
// this app's defaults (see its own doc comment).
void unit_preferences_init(void);

// Returns the currently-selected preferences (by value — a small,
// three-enum struct, cheap to copy and safe to read without locking:
// each read/write of the whole struct executes as a handful of
// consecutive int stores/loads with no cross-task synchronization
// primitive, which is acceptable here because a display preference
// changing mid-read at worst shows one stale field for a single
// render — never a crash or a torn/invalid enum value, since every
// field is always written as a whole valid enum constant).
// Takes no arguments.
// Returns: the current unit_preferences_t. Reflects the last
// unit_preferences_set() call, or the loaded/default value if none has
// been made yet this boot (i.e. before unit_preferences_init() is
// called, this returns whatever zero-initialized static storage holds —
// callers must not call this before boot calls unit_preferences_init()).
unit_preferences_t unit_preferences_get(void);

// Updates the in-memory cache AND persists the new preferences to NVS —
// called by ui/settings_screen.c immediately on every selection change,
// so a change takes effect everywhere (tiles, charts) without a
// separate "Save" step, mirroring iOS's @AppStorage's immediate-persist
// behavior.
// prefs: the new preferences to adopt; must not be NULL. Copied by
// value into the in-memory cache — the caller's struct need not outlive
// this call.
// Returns: nothing (void) — a storage-layer failure while persisting is
// logged (see unit_preferences_store_save()) but doesn't prevent the
// in-memory cache from updating, so the display still reflects the
// user's choice for the rest of this boot even if the NVS write failed.
void unit_preferences_set(const unit_preferences_t *prefs);

// Converts one reading's raw value into its currently-preferred display
// unit — mirrors
// ReadingFormatter.chartValue(measurementID:rawValue:fallbackUnit:preferences:)
// in ios/SenseCAP_Weather/Formatting/UnitConversion.swift, using
// unit_preferences_get()'s current value as `preferences`.
//
// measurement_id: SenseCAP measurement_id string (e.g. "4097" for Air
// Temperature, "4101" for Barometric Pressure, "4105"/"4191" for Wind
// Speed/Peak Wind Gust), or any other string (including the
// "air_quality" sentinel — see ui/tile.h) for which no conversion is
// registered; must not be NULL.
// raw_value: the raw measurement value, in SenseCAP's own unit for this
// measurement_id; any finite double.
// fallback_unit: unit string to report when measurement_id has no
// registered conversion (raw_value is then reported unconverted); must
// not be NULL. May be "" for a unitless measurement.
// out_value: pointer to a double the converted (or passed-through) value
// is written into; must not be NULL.
// out_unit: pointer to a `const char *` the display unit symbol is
// written into; must not be NULL. On return, either points to
// fallback_unit itself (caller-owned, unconverted case) or to one of
// this file's own static string-literal unit symbols (e.g. "\xC2\xB0""F") —
// valid indefinitely either way, safe to hold onto beyond this call.
// Returns: nothing (void).
void unit_preferences_apply(const char *measurement_id, double raw_value, const char *fallback_unit,
                             double *out_value, const char **out_unit);
