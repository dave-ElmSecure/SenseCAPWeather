#pragma once

// Full-screen "inactivity" display — after 10 seconds with no touch
// input anywhere in the app, replaces whatever screen is currently
// showing (the dashboard, a history chart, or Settings) with a minimal
// screen showing only the date, time, and current Air Temperature
// reading; the very next touch anywhere restores whatever was showing
// before. Requested directly: "Implement an inactivity timer which,
// after 10 seconds of inactivity only displays Date, time and the
// current temperature."
//
// Built on LVGL's own built-in activity tracking
// (lv_disp_get_inactive_time()) — every input device read already feeds
// into this automatically (see board/display_init.c's
// touchpad_read_cb()), so this module doesn't need its own touch
// instrumentation; it just polls that value on a timer and switches
// screens via lv_scr_load(), the same mechanism ui/history_chart.c's and
// ui/settings_screen.c's own Back buttons already use.

// Creates the idle screen (not yet loaded) and starts the
// inactivity-watching timer that switches to/from it automatically.
//
// Must be called exactly once, after the dashboard has already been
// created and loaded (lv_scr_act() must be a real, meaningful screen at
// this point) — calling it any earlier (e.g. while a blank/default LVGL
// screen is still active, before onboarding/provisioning has produced
// anything worth showing) would let the idle-watching timer capture that
// placeholder as "the screen to restore," which the very first real
// touch would then incorrectly restore instead of the dashboard. See
// app_main.c's start_dashboard_task(), which calls this right after its
// own lv_scr_load(s_dashboard).
// Takes no arguments.
// Returns: nothing (void). Must be called from the LVGL task, or with
// display_lvgl_lock() held — it creates LVGL objects and an lv_timer,
// like any other LVGL-touching call from outside lvgl_task.
void idle_screen_init(void);
