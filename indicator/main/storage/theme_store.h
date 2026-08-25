#pragma once

#include "esp_err.h"

// Persists the user's chosen Light/Dark appearance in the "nvs" flash
// partition (see ../../partitions.csv) — the on-device analog to iOS's
// AppTheme.swift's `@AppStorage("appTheme")`, minus its "System" option:
// this device has no OS-level appearance setting to defer to the way a
// phone does, so only Light and Dark are offered (see
// ui/settings_screen.h). Pure persistence layer: board/display_init.h is
// what actually applies a theme to the running UI; this file only
// stores/retrieves which one the user picked.

// The two appearances this device supports. Stored in NVS as this
// enum's underlying int value (0 or 1).
typedef enum {
    APP_THEME_LIGHT = 0,
    APP_THEME_DARK = 1,
} app_theme_t;

// Must be called once after nvs_flash_init(), before any other function
// in this file.
// Takes no arguments.
// Returns: ESP_OK always in the current implementation (there is nothing
// this function can currently fail to do), kept as esp_err_t for the
// same future-proofing reason as credentials_store_init().
esp_err_t theme_store_init(void);

// Loads the user's saved theme, falling back to APP_THEME_LIGHT (this
// app's original, pre-this-feature appearance, so a fresh device or one
// where NVS was erased looks the same as before this feature existed)
// if nothing has been saved yet.
// out: pointer to a caller-owned app_theme_t to fill in; must not be
// NULL.
// Returns: ESP_OK always in the current implementation (an NVS-level
// read failure is treated the same as "not saved yet" — the default is
// used either way).
esp_err_t theme_store_load(app_theme_t *out);

// Persists the given theme, overwriting anything previously saved.
// theme: the theme to save; any app_theme_t value.
// Returns: ESP_OK on success, or an esp_err_t (e.g. ESP_ERR_NVS_* on an
// NVS open/write/commit failure) on failure.
esp_err_t theme_store_save(app_theme_t theme);
