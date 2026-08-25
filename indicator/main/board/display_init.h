#pragma once

#include "esp_err.h"

// Display/touch bring-up.
//
// The Indicator's screen and touch controller are driven by the RP2040,
// not directly by the ESP32-S3 this app's code runs on; the two MCUs talk
// over a link Seeed's board-support ("bsp") component already implements
// (see components/bsp/src/boards/sensecap_indicator_board.c in
// https://github.com/Seeed-Solution/SenseCAP_Indicator_ESP32, referenced
// by this project rather than reimplemented — see ../../CMakeLists.txt's
// EXTRA_COMPONENT_DIRS). This file is this app's own LVGL "port" layer on
// top of that component — display buffer, flush callback, touch indev —
// adapted from that repo's examples/indicator_basis/main/lv_port.c to
// this app's simpler needs (no direct-mode/tear-avoidance double
// buffering: a slow-updating weather dashboard doesn't need it, and
// skipping it means this file doesn't need bsp_lcd_get_frame_buffer()'s
// RGB-panel-specific path).
//
// Initializes bsp_board_init() (LCD panel, touch, IO expander, RP2040
// reset sequencing — everything in the vendored bsp component), then
// LVGL itself: display driver + draw buffer, touch input device, tick
// timer, and the task that pumps lv_timer_handler(). Must succeed, and
// must be called, before any lv_obj_create()/lv_scr_load() call
// elsewhere in this app.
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
