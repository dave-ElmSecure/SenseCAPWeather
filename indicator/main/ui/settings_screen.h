#pragma once

// Full-screen "Settings" page — on iOS this app's SettingsView.swift
// splits its equivalent content across a top-level Settings list and two
// drill-down pages (AppearanceSettingsView, UnitsSettingsView); this
// device flattens all of it onto one screen instead (Appearance,
// Temperature, Pressure, Wind Speed, in that order — same section
// titles as their iOS counterparts), adapted to a row-of-buttons layout
// instead of a navigable Picker, since this screen has no reason to hide
// the options behind a drill-down the way a phone's Settings app
// conventionally does — each category only ever has 2-5 short-labeled
// options, all of which fit on screen at once. Reached via a small
// gear-icon button floating over the dashboard's top-right corner (see
// ui/dashboard_tileview.c).
//
// The Appearance row (Light/Dark — see board/display_init.h's
// display_set_theme()/storage/theme_store.h) applies and shows its
// effect immediately, since it restyles every object already on screen,
// this settings page included. The Temperature/Pressure/Wind Speed rows
// (see format/unit_preferences.h's unit_preferences_set()) also take
// effect immediately in storage and in-memory, but the dashboard behind
// this screen only visibly reflects the change once this screen is
// dismissed (via ui/dashboard_tileview.h's
// dashboard_tileview_refresh_display()) — there is no separate "Save"
// step for any of the four rows, matching iOS's @AppStorage-backed
// Pickers' immediate-persist behavior.

// Creates and loads a new full-screen "Settings" page. The screen's back
// button (top-left) returns to the dashboard.
// Takes no arguments.
// Must be called from the LVGL task (it creates/loads LVGL objects
// directly, with no locking of its own) — dashboard_tileview.c's
// settings-button tap handler, which runs inside an LVGL event callback,
// satisfies this.
// Returns: nothing (void).
void settings_screen_show(void);
