#pragma once

// Persists the Settings screen's Brightness and Night Dimming choices in
// NVS (namespace "sensecap_bright") — the same pure-persistence role
// storage/screen_timeout_store.h plays for Screen Timeout. ui/night_dim.h
// is what applies them.

#include "esp_err.h"

// The four Brightness choices, stored as this enum's int value (0–3).
// The percentages are BRIGHTNESS_PERCENT[] in brightness_store.c.
typedef enum {
    BRIGHTNESS_25 = 0,
    BRIGHTNESS_50 = 1,
    BRIGHTNESS_75 = 2,
    BRIGHTNESS_100 = 3,
} brightness_level_t;

// The Night Dimming choices, stored as this enum's int value (0–3): off,
// or the night window during which the screen dims (see ui/night_dim.h).
typedef enum {
    NIGHT_DIM_OFF = 0,
    NIGHT_DIM_9PM_6AM = 1,
    NIGHT_DIM_10PM_7AM = 2,
    NIGHT_DIM_11PM_7AM = 3,
} night_dim_t;

// Must be called once after nvs_flash_init().
// Takes no arguments.
// Returns: ESP_OK always (kept as esp_err_t like the other stores).
esp_err_t brightness_store_init(void);

// Loads both choices, falling back to BRIGHTNESS_100 / NIGHT_DIM_OFF (how
// the screen behaved before these settings existed) when nothing is saved
// or a stored value is out of range.
// out_level: receives the brightness; must not be NULL.
// out_night: receives the night-dimming choice; must not be NULL.
// Returns: ESP_OK always (a read failure is treated as "not saved").
esp_err_t brightness_store_load(brightness_level_t *out_level, night_dim_t *out_night);

// Saves the brightness choice.
// level: any brightness_level_t.
// Returns: ESP_OK, or the NVS error.
esp_err_t brightness_store_save_level(brightness_level_t level);

// Saves the night-dimming choice.
// night: any night_dim_t.
// Returns: ESP_OK, or the NVS error.
esp_err_t brightness_store_save_night(night_dim_t night);

// The backlight percentage for a brightness choice.
// level: any brightness_level_t (out-of-range values give 100).
// Returns: 25, 50, 75, or 100.
int brightness_level_percent(brightness_level_t level);
