#pragma once

// Full-screen "Units" preferences page — mirrors UnitsSettingsView in
// ios/WeatherStation/Views/SettingsView.swift (same three categories,
// same section titles: "Temperature", "Pressure", "Wind Speed"), adapted
// to a row-of-buttons layout instead of a navigable Picker, since this
// screen has no reason to hide the options behind a second drill-down
// level the way a phone's Settings app conventionally does — each
// category only ever has 2-5 short-labeled options, all of which fit on
// screen at once. Reached via a small gear-icon button floating over the
// dashboard's top-right corner (see ui/dashboard_tileview.c) — this app
// has no other settings to group it with, so there's no separate
// top-level "Settings" screen the way iOS has one.
//
// Selecting an option takes effect immediately (see
// format/unit_preferences.h's unit_preferences_set()) and is reflected
// on the dashboard as soon as this screen is dismissed (via
// ui/dashboard_tileview.h's dashboard_tileview_refresh_display()) —
// there is no separate "Save" step, matching iOS's @AppStorage-backed
// Pickers' immediate-persist behavior.

// Creates and loads a new full-screen "Units" preferences page. The
// screen's back button (top-left) returns to the dashboard.
// Takes no arguments.
// Must be called from the LVGL task (it creates/loads LVGL objects
// directly, with no locking of its own) — dashboard_tileview.c's
// settings-button tap handler, which runs inside an LVGL event callback,
// satisfies this.
// Returns: nothing (void).
void settings_screen_show(void);
