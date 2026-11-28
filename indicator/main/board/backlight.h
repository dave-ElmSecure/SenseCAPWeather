#pragma once

// Dimmable LCD backlight. Seeed's BSP (bsp_lcd.c) only drives the
// backlight pin (GPIO 45, active high) as a plain on/off GPIO; this takes
// that pin over with an LEDC PWM channel instead — the same LEDC setup
// Seeed's own indicator_openai example uses for its brightness control —
// so the brightness can be set from 1 to 100%. Used by ui/night_dim.h.

#include <stdint.h>
#include "esp_err.h"

// Configures the LEDC timer/channel on the backlight pin at full
// brightness (so taking the pin over from the BSP's GPIO doesn't flicker).
// Must be called once, after display_init() (which configures the pin).
// Takes no arguments.
// Returns: ESP_OK, or the LEDC driver's error (the backlight then simply
// stays at the BSP's full-on level, and backlight_set_percent() is a
// no-op).
esp_err_t backlight_init(void);

// Sets the backlight brightness.
// percent: 1–100; values outside that range are clamped (0 is never
// used — a fully dark screen would look like a crash).
// Returns: nothing (void). Safe from any task (LEDC duty updates are
// internally locked by the driver).
void backlight_set_percent(uint8_t percent);
