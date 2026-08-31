#pragma once

#include "esp_err.h"

// Persists the user's chosen display units for Temperature/Pressure/Wind
// Speed in the "nvs" flash partition (see ../../partitions.csv) — the
// on-device analog to iOS's UnitPreferences.swift's `@AppStorage`-backed
// UnitPreferenceKeys. Pure persistence layer: main/format/unit_preferences.h
// is what UI code actually calls into day to day (it wraps this with an
// in-memory cache and the measurement-id-aware conversion logic); nothing
// outside that file should need to call directly into this one.

// User-selectable display unit for Air Temperature (measurement_id
// "4097") — mirrors TemperatureUnit in
// ios/SenseCAP_Weather/Formatting/UnitPreferences.swift. SenseCAP's own
// raw unit is Celsius, so UNIT_TEMPERATURE_CELSIUS is a pass-through.
// Stored in NVS as this enum's underlying int value (0 or 1).
typedef enum {
    UNIT_TEMPERATURE_CELSIUS = 0,
    UNIT_TEMPERATURE_FAHRENHEIT = 1,
} unit_temperature_t;

// User-selectable display unit for Barometric Pressure (measurement_id
// "4101") — mirrors PressureUnit in UnitPreferences.swift. SenseCAP's own
// raw unit is pascals; every case here is a conversion away from it (raw
// pascals isn't itself offered as a display option, matching iOS). Stored
// in NVS as this enum's underlying int value (0-2).
typedef enum {
    UNIT_PRESSURE_INHG = 0,
    UNIT_PRESSURE_MMHG = 1,
    UNIT_PRESSURE_HPA = 2,
} unit_pressure_t;

// User-selectable display unit for Wind Speed / Peak Wind Gust
// (measurement_ids "4105"/"4191") — mirrors SpeedUnit in
// UnitPreferences.swift. SenseCAP's own raw unit is meters/second, so
// UNIT_SPEED_MPS is a pass-through. UNIT_SPEED_SMOOTS_PER_FORTNIGHT is
// the same whimsical unit iOS offers — see
// uc_mps_to_smoots_per_fortnight()'s doc comment in
// format/unit_conversion.h for why it exists. Stored in NVS as this
// enum's underlying int value (0-4).
typedef enum {
    UNIT_SPEED_MPS = 0,
    UNIT_SPEED_KNOTS = 1,
    UNIT_SPEED_MPH = 2,
    UNIT_SPEED_KPH = 3,
    UNIT_SPEED_SMOOTS_PER_FORTNIGHT = 4,
} unit_speed_t;

// The three unit choices bundled together — mirrors the UnitPreferences
// struct in UnitPreferences.swift.
typedef struct {
    unit_temperature_t temperature;
    unit_pressure_t pressure;
    unit_speed_t speed;
} unit_preferences_t;

// Must be called once after nvs_flash_init(), before any other function
// in this file.
// Takes no arguments.
// Returns: ESP_OK always in the current implementation (there is nothing
// this function can currently fail to do), kept as esp_err_t for the
// same future-proofing reason as credentials_store_init().
esp_err_t unit_preferences_store_init(void);

// Loads the user's saved unit preferences, falling back independently
// per field to this app's defaults (Fahrenheit/inHg/knots — matching
// UnitPreferenceKeys.defaultTemperature/defaultPressure/defaultSpeed in
// UnitPreferences.swift, so a fresh device looks the same as this app's
// single-unit behavior did before this feature existed) for any field
// that was never saved. Unlike credentials_store_load(), this never
// reports "nothing saved yet" as an error — every field always has a
// well-defined value to return.
// out: pointer to a caller-owned unit_preferences_t to fill in; must not
// be NULL.
// Returns: ESP_OK always in the current implementation (an NVS-level
// read failure for one field is treated the same as "not saved yet" —
// that field's default is used either way).
esp_err_t unit_preferences_store_load(unit_preferences_t *out);

// Persists unit preferences, overwriting anything previously saved for
// each of the three fields.
// prefs: pointer to the preferences to save; must not be NULL.
// Returns: ESP_OK on success, or an esp_err_t (e.g. ESP_ERR_NVS_* on an
// NVS open/write/commit failure) if any part of the save didn't
// complete — on failure, some fields may have been written and others
// not (partial write is possible; this function doesn't roll back on
// error).
esp_err_t unit_preferences_store_save(const unit_preferences_t *prefs);
