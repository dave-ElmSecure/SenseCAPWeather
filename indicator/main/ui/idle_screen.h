#pragma once

#include <stdbool.h>
#include "../storage/screen_timeout_store.h"

// Full-screen "inactivity" display — after a user-configurable timeout
// (see idle_screen_set_timeout() below; 10 seconds by default) with no
// touch input anywhere in the app, replaces whatever screen is currently
// showing (the dashboard, a history chart, or Settings) with a minimal
// screen showing only the date, time, and current Air Temperature
// reading; the very next touch anywhere restores whatever was showing
// before. Requested directly, originally: "Implement an inactivity
// timer which, after 10 seconds of inactivity only displays Date, time
// and the current temperature." The timeout itself was fixed at 10
// seconds until requested directly, later: "Add a setting that allows
// me to set the screen timeout to one of: 10s,30s,1min,10min,off" — see
// ui/settings_screen.h's Screen Timeout row.
//
// Built on LVGL's own built-in activity tracking
// (lv_disp_get_inactive_time()) — every input device read already feeds
// into this automatically (see board/display_init.c's
// touchpad_read_cb()), so this module doesn't need its own touch
// instrumentation; it just polls that value on a timer and switches
// screens via lv_scr_load(), the same mechanism ui/history_chart.c's and
// ui/settings_screen.c's own Back buttons already use.

// Creates the idle screen (not yet loaded), loads the user's saved
// timeout from storage/screen_timeout_store.h (defaulting to
// SCREEN_TIMEOUT_10S if nothing was ever saved — see that header's own
// doc comment), and starts the inactivity-watching timer that switches
// to/from the idle screen automatically.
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

// Applies `timeout` immediately — updates what this module's own
// polling timer compares lv_disp_get_inactive_time() against on its very
// next tick (at most one poll interval later; see idle_screen.c's
// IDLE_POLL_INTERVAL_MS) — but does NOT persist it. The caller
// (ui/settings_screen.c) is responsible for calling
// storage/screen_timeout_store.h's screen_timeout_store_save() itself —
// same split as board/display_init.h's display_set_theme() (applies to
// the running UI) vs. storage/theme_store.h (persists).
//
// timeout: the new timeout to apply; any screen_timeout_t value.
// Returns: nothing (void). If the idle screen is currently showing and
// `timeout` is SCREEN_TIMEOUT_OFF, exits idle immediately rather than
// waiting for the next poll tick to notice — so turning the timeout off
// while already idle brings the previous screen back right away, not up
// to a full poll interval later.
void idle_screen_set_timeout(screen_timeout_t timeout);

// Returns the timeout most recently applied via idle_screen_set_timeout()
// (or loaded from storage/screen_timeout_store.h at idle_screen_init()
// time, if idle_screen_set_timeout() hasn't been called since) — mirrors
// board/display_init.h's display_get_theme()'s own "read the in-memory
// current value, so the caller doesn't need its own separate NVS read"
// role; used by ui/settings_screen.c to know which Screen Timeout button
// to highlight when Settings is opened.
// Takes no arguments.
// Returns: the current screen_timeout_t. Before idle_screen_init() has
// run this boot, returns this file's own static default, SCREEN_TIMEOUT_10S
// — no caller in this app currently needs the value before that point.
screen_timeout_t idle_screen_get_timeout(void);

// Whether the idle screen is showing right now — read by ui/night_dim.c,
// which dims the backlight at night only while idle.
// Takes no arguments. LVGL task (or display_lvgl_lock() held).
// Returns: true while the idle screen is the active screen.
bool idle_screen_is_idle(void);
