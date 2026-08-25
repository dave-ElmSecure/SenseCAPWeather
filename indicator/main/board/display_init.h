#pragma once

#include "esp_err.h"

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
esp_err_t display_init(void);

// LVGL is not thread-safe: every LVGL call from any task other than the
// one that pumps lv_timer_handler() (the task display_init() creates)
// must be wrapped in display_lvgl_lock()/display_lvgl_unlock() — matches
// Seeed's own lv_port.c's lv_port_sem_take()/lv_port_sem_give(), which
// this file's boot-crash history (see README.md's "What's stubbed") is
// exactly what happens when that's skipped: app_main.c's start_dashboard()
// and refresh_task(), and history_chart.c's fetch_task(), all touch LVGL
// objects from outside lvgl_task and must take this lock around doing so.
// Calls made from *inside* an LVGL event callback (touch handlers, an
// lv_async_call callback) don't need it — those already run on lvgl_task,
// inside the very lv_timer_handler() call this lock already covers.
void display_lvgl_lock(void);
void display_lvgl_unlock(void);
