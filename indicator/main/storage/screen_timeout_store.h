#pragma once

#include "esp_err.h"

// Persists the user's chosen screen (inactivity) timeout in the "nvs"
// flash partition (see ../../partitions.csv) — the on-device analog to
// storage/theme_store.h's Light/Dark persistence, for
// ui/idle_screen.h's inactivity timer instead. Requested directly: "Add
// a setting that allows me to set the screen timeout to one of:
// 10s,30s,1min,10min,off." Pure persistence layer: ui/idle_screen.h is
// what actually applies a timeout to the running inactivity timer; this
// file only stores/retrieves which one the user picked.

// The five timeouts this device offers, in the fixed order requested —
// stored in NVS as this enum's underlying int value (0-4).
// SCREEN_TIMEOUT_OFF disables the inactivity screen entirely (see
// ui/idle_screen.h's idle_screen_set_timeout()) — there is no "never"
// numeric millisecond value for it; callers must check for this case
// specially rather than converting it to a duration.
typedef enum {
    SCREEN_TIMEOUT_10S = 0,
    SCREEN_TIMEOUT_30S = 1,
    SCREEN_TIMEOUT_1MIN = 2,
    SCREEN_TIMEOUT_10MIN = 3,
    SCREEN_TIMEOUT_OFF = 4,
} screen_timeout_t;

// Must be called once after nvs_flash_init(), before any other function
// in this file.
// Takes no arguments.
// Returns: ESP_OK always in the current implementation (there is nothing
// this function can currently fail to do), kept as esp_err_t for the
// same future-proofing reason as credentials_store_init()/
// theme_store_init().
esp_err_t screen_timeout_store_init(void);

// Loads the user's saved screen timeout, falling back to
// SCREEN_TIMEOUT_10S (this app's original, pre-this-feature fixed
// 10-second inactivity timeout, so a fresh device or one where NVS was
// erased behaves exactly as it did before this feature existed) if
// nothing has been saved yet.
// out: pointer to a caller-owned screen_timeout_t to fill in; must not
// be NULL.
// Returns: ESP_OK always in the current implementation (an NVS-level
// read failure is treated the same as "not saved yet" — the default is
// used either way).
esp_err_t screen_timeout_store_load(screen_timeout_t *out);

// Persists the given timeout, overwriting anything previously saved.
// timeout: the timeout to save; any screen_timeout_t value.
// Returns: ESP_OK on success, or an esp_err_t (e.g. ESP_ERR_NVS_* on an
// NVS open/write/commit failure) on failure.
esp_err_t screen_timeout_store_save(screen_timeout_t timeout);
