#pragma once

// Applies the Settings screen's Brightness and Night Dimming choices to
// the backlight (board/backlight.h). Normally the screen is at the chosen
// brightness; during the chosen night window (e.g. 10 PM–7 AM, in the
// station's local time — format/local_time.h) it drops to
// NIGHT_DIM_PERCENT while the idle screen is showing, or the whole night
// when Screen Timeout is Off (there's no idle screen then). A touch
// leaves the idle screen and so brings the normal brightness back until
// the next timeout.

#include <stdbool.h>
#include "../storage/brightness_store.h"

// Backlight percentage while dimmed at night: 10%. Fixed.
#define NIGHT_DIM_PERCENT 10

// Loads the saved choices, applies them, and starts a 30-second timer that
// re-checks the night window. Call once, after backlight_init(), from the
// LVGL task or with display_lvgl_lock() held (it creates an lv_timer).
// Takes no arguments.
// Returns: nothing (void).
void night_dim_init(void);

// Re-evaluates and applies the backlight level right now — called by the
// timer above and by ui/idle_screen.c whenever the idle screen appears or
// goes away. LVGL task (or display_lvgl_lock() held).
// Takes no arguments.
// Returns: nothing (void).
void night_dim_update(void);

// Applies a new Brightness choice at once (doesn't save it — the Settings
// screen calls brightness_store_save_level() itself).
// level: any brightness_level_t.
// Returns: nothing (void).
void night_dim_set_brightness(brightness_level_t level);

// Applies a new Night Dimming choice at once (doesn't save it).
// night: any night_dim_t.
// Returns: nothing (void).
void night_dim_set_schedule(night_dim_t night);

// The Brightness choice in effect, for the Settings screen's highlight.
// Takes no arguments.
// Returns: the current brightness_level_t.
brightness_level_t night_dim_get_brightness(void);

// The Night Dimming choice in effect, for the Settings screen's highlight.
// Takes no arguments.
// Returns: the current night_dim_t.
night_dim_t night_dim_get_schedule(void);

// Whether `hour` (0–23, local time) is inside a night window.
// night: the schedule; NIGHT_DIM_OFF always gives false.
// hour: local hour of day, 0–23.
// Returns: true if `hour` falls in [start, end) of the window, which wraps
// past midnight (e.g. 22–7 covers 22:00–06:59).
bool night_dim_is_night_hour(night_dim_t night, int hour);
