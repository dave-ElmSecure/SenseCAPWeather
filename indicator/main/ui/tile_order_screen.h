#pragma once

// Settings → Tile Order: a full-screen page, reached from the Settings
// screen (ui/settings_screen.h), listing the dashboard's tiles in their
// current order — SenseCAP readings, Air Quality, and the onboard-sensor
// tiles — each row with an eye button to hide or show the tile and ▲/▼
// buttons to move it one place, plus a Reset button for the default order
// with every tile shown. A hidden tile stays listed (dimmed, with a
// closed eye) and keeps its place. The Indicator's counterpart to the
// iOS/macOS/Windows apps' Tile Order page; ▲/▼ buttons rather than drag
// handles, since dragging a row on this small resistive-feel touchscreen is
// far less reliable than tapping a button.
//
// Every move is saved at once (storage/tile_order_store.h) and the
// dashboard is rebuilt behind this screen, so it's already rearranged when
// the user goes back. Back returns to the Settings screen.

// Builds and shows the Tile Order screen, remembering the current screen
// (Settings) to return to on Back. Must be called from the LVGL task (it's
// only ever called from the Settings screen's button handler).
// Takes no arguments.
// Returns: nothing (void).
void tile_order_screen_show(void);
