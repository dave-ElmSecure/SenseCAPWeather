#pragma once

#include "esp_err.h"
#include "../storage/theme_store.h"

// Display/touch bring-up.
//
// The LCD panel is driven directly by the ESP32-S3's own RGB-parallel LCD
// peripheral (per bsp's own board_res_desc_t: LCD_IFACE_RGB, with real
// GPIO_LCD_DATA0-15/HSYNC/VSYNC/DE/PCLK pins) — not proxied through the
// RP2040 the way this file previously assumed (that assumption came from
// an external, unverified source; the RP2040's actual role here wasn't
// investigated further since it isn't needed for this fix). What that
// RGB interface means in practice: the hardware continuously DMA-scans a
// dedicated frame buffer to the physical screen at all times, unlike an
// SPI/8080 panel that just holds whatever was last written — so LVGL
// must render into a double-buffered "direct mode" pair (see
// direct_mode_copy_cb() in the .c file) rather than flushing arbitrary
// small rectangles into a single buffer, or writes race the live scan-out
// and visibly corrupt (this app's own "elements jumping around the
// screen with no touch involved" bug — see indicator/README.md's "Fixed
// after first hardware test" for the full story of getting this wrong
// once already). Seeed's board-support ("bsp") component (see
// components/bsp/src/boards/sensecap_indicator_board.c in
// https://github.com/Seeed-Solution/SenseCAP_Indicator_ESP32, referenced
// by this project rather than reimplemented — see ../../CMakeLists.txt's
// EXTRA_COMPONENT_DIRS) implements the actual panel/touch/IO-expander
// driving; this file is this app's own LVGL "port" layer on top of it —
// display buffer, flush callback, touch indev — ported from that repo's
// examples/indicator_basis/main/lv_port.c's CONFIG_LCD_LVGL_DIRECT_MODE
// path specifically (not its simpler non-direct-mode branch, which is
// for different, non-RGB-interface boards that same file also supports).
//
// Initializes bsp_board_init() (LCD panel, touch, IO expander — everything
// in the vendored bsp component), then LVGL itself: display driver + the
// two hardware frame buffers, touch input device, tick timer, and the
// task that pumps lv_timer_handler(). Must succeed, and must be called,
// before any lv_obj_create()/lv_scr_load() call elsewhere in this app.
// Takes no arguments. Must be called exactly once, from app_main()'s own
// task, before Wi-Fi is brought up (see app_main.c's boot-sequence doc
// comment for why that ordering matters).
// Returns: ESP_OK on success. On failure, returns ESP_ERR_NO_MEM (LVGL
// mutex or frame-buffer allocation failed) or another esp_err_t
// propagated from bsp_board_init()/start_lv_tick() — the caller
// (app_main.c) wraps this in ESP_ERROR_CHECK(), so any non-OK return
// aborts the app (this function has no code path that's safe to continue
// past, unlike wifi_connect()'s deliberately-non-fatal failure).
esp_err_t display_init(void);

// LVGL is not thread-safe: every LVGL call from any task other than the
// one that pumps lv_timer_handler() (the task display_init() creates)
// must be wrapped in display_lvgl_lock()/display_lvgl_unlock() — matches
// Seeed's own lv_port.c's lv_port_sem_take()/lv_port_sem_give(), which
// this file's boot-crash history (see README.md's "What's stubbed") is
// exactly what happens when that's skipped: app_main.c's start_dashboard()
// and refresh_task() touch LVGL objects from outside lvgl_task and must
// take this lock around doing so.
// Calls made from *inside* an LVGL event callback (touch handlers, an
// lv_async_call callback) don't need it — those already run on lvgl_task,
// inside the very lv_timer_handler() call this lock already covers.
//
// display_lvgl_lock(): takes no arguments; blocks indefinitely
// (portMAX_DELAY) until the lock is acquired — never times out, never
// fails. Returns nothing (void). Must be paired with a matching
// display_lvgl_unlock() call; not reentrant (calling it twice from the
// same task without an intervening unlock deadlocks that task against
// itself).
void display_lvgl_lock(void);
// display_lvgl_unlock(): takes no arguments; releases the lock taken by
// a prior display_lvgl_lock() call from the same task. Returns nothing
// (void). Calling this without holding the lock is undefined behavior
// (per FreeRTOS semaphore semantics) — every call site in this app
// always pairs it with a preceding display_lvgl_lock().
void display_lvgl_unlock(void);

// Applies `theme` immediately, to every object already on screen as well
// as any created afterward — the on-device analog to iOS's
// AppTheme.swift being applied via SenseCAP_WeatherApp.swift's
// .preferredColorScheme(theme.colorScheme). Called once at boot (after
// loading the saved/default theme from storage/theme_store.h — see
// app_main.c) and again every time the user picks a different option on
// ui/settings_screen.h's Appearance row.
//
// theme: APP_THEME_LIGHT or APP_THEME_DARK. Must be called after
// display_init() has already registered the display driver (this
// function calls lv_theme_default_init(), which needs a valid
// lv_disp_t* — lv_disp_get_default() only returns one once
// display_init() has run).
// Returns: nothing (void). Must be called from the LVGL task, or with
// display_lvgl_lock() held — like any other LVGL call from outside
// lvgl_task, this one touches LVGL's global theme/style state and every
// existing on-screen object.
void display_set_theme(app_theme_t theme);

// Returns the theme most recently applied via display_set_theme() —
// lets ui/settings_screen.c sync its Appearance row's initial button
// selection without needing its own separate NVS read.
// Takes no arguments.
// Returns: the current app_theme_t. Before the first display_set_theme()
// call this boot, returns this file's own static default,
// APP_THEME_LIGHT — callers that need the *saved* preference before
// display_set_theme() has run should read storage/theme_store.h
// directly instead (see app_main.c's boot sequence, which does exactly
// that).
app_theme_t display_get_theme(void);
