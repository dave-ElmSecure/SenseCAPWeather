#include "display_init.h"

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "rom/cache.h"
#include "lvgl.h"
#include "bsp_board.h"
#include "bsp_lcd.h"
#include "indev/indev.h"
#include "fonts/sensecap_fonts.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "display_init";

// The LVGL v8 display driver struct — must outlive display_init() (LVGL
// keeps a pointer into it via lv_disp_drv_register()), hence static
// rather than stack-local. Populated once in display_init() and never
// modified afterward; flush_ready_cb()/flush_is_last_cb() pass &s_disp_drv
// into LVGL's own lv_disp_flush_ready()/lv_disp_flush_is_last() calls.
static lv_disp_drv_t s_disp_drv;
// The LVGL v8 touch input-device driver struct — same
// must-outlive-registration reasoning as s_disp_drv above. Only
// populated (and lv_indev_drv_register()'d) when the board reports a
// touch panel (brd->BSP_INDEV_IS_TP is true); left zero-initialized
// otherwise, in which case nothing references it again.
static lv_indev_drv_t s_indev_drv_tp;

// Guards every LVGL call made from outside lvgl_task — see
// display_lvgl_lock()'s doc comment in display_init.h.
static SemaphoreHandle_t s_lvgl_mutex;

// The theme most recently applied via display_set_theme() — see
// display_get_theme()'s doc comment in display_init.h. Defaults to
// APP_THEME_LIGHT (this app's original, pre-this-feature appearance)
// until the first real display_set_theme() call, which app_main.c makes
// during boot right after display_init() succeeds.
static app_theme_t s_current_theme = APP_THEME_LIGHT;

// This board's touch-coordinate transform and screen size, cached from
// bsp_board_get_description() in display_init() for touchpad_read_cb()
// to apply. board_res_desc_t's own TOUCH_PANEL_SWAP_XY/INVERSE_X/
// INVERSE_Y come from the active CONFIG_LCD_EVB_SCREEN_ROTATION_* choice
// (ROTATION_0 for this project — matches indicator_basis's own pinned
// value — which reports all three as false/no-op). Empirically, on real
// hardware, that's wrong for both X and Y: taps land mirrored on both
// axes (tapping the on-screen top-left hit whatever's at the bottom-right
// instead — verified via history_chart.c's Back button), and swipes on
// the dashboard tileview went backwards for the same reason on X (LVGL's
// tileview scroll direction is driven by the same reported X).
// s_touch_inverse_x/y are therefore forced true below rather than
// trusting board_res_desc_t's (apparently incorrect, for this touch
// controller) INVERSE_X/Y — see display_init()'s doc comment where
// they're set.
//
// s_touch_swap_xy: whether touchpad_read_cb() should swap the raw x/y
// readings before applying inversion — set from
// brd->TOUCH_PANEL_SWAP_XY (false for this project's fixed
// ROTATION_0 config, so this is currently always false in practice,
// but the code path is kept generic).
static bool s_touch_swap_xy;
// s_touch_inverse_x: whether touchpad_read_cb() should mirror the x
// coordinate as (s_lcd_width - 1 - x). Forced true in display_init()
// (not taken from the board descriptor) — see the doc comment above.
static bool s_touch_inverse_x;
// s_touch_inverse_y: whether touchpad_read_cb() should mirror the y
// coordinate as (s_lcd_height - 1 - y). Forced true in display_init()
// (not taken from the board descriptor) — see the doc comment above.
static bool s_touch_inverse_y;
// Panel width in pixels, cached from brd->LCD_WIDTH; used by
// touchpad_read_cb() to mirror x when s_touch_inverse_x is set. Fixed at
// 480 for this hardware (the SenseCAP Indicator's 3.95" 480x480 panel),
// but read from the board descriptor rather than hardcoded.
static uint16_t s_lcd_width;
// Panel height in pixels, cached from brd->LCD_HEIGHT; same role as
// s_lcd_width above, for the y axis. Fixed at 480 for this hardware.
static uint16_t s_lcd_height;

// See display_init.h for this function's full argument/return-value
// contract.
void display_lvgl_lock(void)
{
    xSemaphoreTake(s_lvgl_mutex, portMAX_DELAY);
}

// See display_init.h for this function's full argument/return-value
// contract.
void display_lvgl_unlock(void)
{
    xSemaphoreGive(s_lvgl_mutex);
}

// bsp_lcd's "flush committed" callback — tells LVGL the panel has
// finished displaying the buffer it last flushed, so LVGL can start
// rendering into the other one.
// user_ctx: opaque context pointer bsp_lcd passes through unchanged from
// bsp_lcd_set_cb()'s registration call; unused here (this callback
// doesn't need any context beyond the fixed &s_disp_drv it always
// operates on).
// Returns: false always — matches bsp_lcd_set_cb()'s ISR-callback
// contract (see its own doc comment): true would request a
// portYIELD_FROM_ISR, which this callback never needs since it does no
// work that could unblock a higher-priority task.
static bool flush_ready_cb(void *user_ctx)
{
    (void)user_ctx;
    lv_disp_flush_ready(&s_disp_drv);
    return false; // no portYIELD_FROM_ISR needed — see bsp_lcd_set_cb's doc comment
}

// bsp_lcd's "is this the last flush in the current refresh cycle"
// query callback — used by bsp_lcd internally to know when it may
// safely swap the two hardware frame buffers.
// Takes no arguments.
// Returns: whatever LVGL's own lv_disp_flush_is_last(&s_disp_drv) reports
// (true/false) for the display currently being refreshed.
static bool flush_is_last_cb(void)
{
    return lv_disp_flush_is_last(&s_disp_drv);
}

// LVGL's display-flush callback — called by LVGL whenever it wants a
// rendered area pushed to the physical panel.
// drv: the display driver LVGL is flushing for; unused here (this app
// has exactly one display, always &s_disp_drv, so there's nothing to
// distinguish).
// area: the rectangular region to flush, in panel pixel coordinates; its
// x1/y1 (top-left) are inclusive per LVGL's lv_area_t convention, and so
// are x2/y2 (bottom-right) — hence the "+1" conversion below to
// bsp_lcd_flush()'s exclusive-bound contract. Must not be NULL.
// color_p: pointer to the rendered pixel data for `area`, in bsp_lcd's
// expected RGB565 format, laid out row-major; must not be NULL.
// Returns: nothing (void) — LVGL is later told the flush completed via
// flush_ready_cb() above, not via this function's return.
static void disp_flush_cb(lv_disp_drv_t *drv, const lv_area_t *area, lv_color_t *color_p)
{
    (void)drv;
    // x2/y2 are inclusive in LVGL's lv_area_t but exclusive in
    // bsp_lcd_flush()'s contract — mirrors Seeed's own lv_port.c disp_flush().
    bsp_lcd_flush(area->x1, area->y1, area->x2 + 1, area->y2 + 1, (const void *)color_p);
}

// Direct-mode's "copy the parts that didn't change" step — required
// because in direct mode LVGL renders straight into whichever of the two
// hardware frame buffers isn't currently being scanned out, but only
// repaints the areas it knows changed ("invalidated"); everything else in
// that buffer is stale (whatever was there two frames ago) unless copied
// forward from the buffer that *was* just displayed. Exact port of
// indicator_basis's own lv_port.c's lv_port_direct_mode_copy() — this is
// genuinely how bsp_lcd_direct_mode_register()'s callback contract works
// for this panel, not something to simplify.
// Takes no arguments (reads the currently-refreshing display's state via
// LVGL's own _lv_refr_get_disp_refreshing() global accessor).
// Returns: nothing (void) — copies pixel data between the two hardware
// frame buffers in place and writes back the CPU cache for the copied
// regions (Cache_WriteBack_Addr()); has no result to report beyond that
// side effect.
static void direct_mode_copy_cb(void)
{
    lv_disp_t *disp_refr = _lv_refr_get_disp_refreshing();

    uint8_t *buf_act = disp_refr->driver->draw_buf->buf_act;
    uint8_t *buf1 = disp_refr->driver->draw_buf->buf1;
    uint8_t *buf2 = disp_refr->driver->draw_buf->buf2;
    int h_res = disp_refr->driver->hor_res;

    uint8_t *fb_from = buf_act;
    uint8_t *fb_to = (fb_from == buf1) ? buf2 : buf1;

    uint32_t bytes_per_line = h_res * 2; // RGB565

    for (int32_t i = 0; i < disp_refr->inv_p; i++) {
        if (disp_refr->inv_area_joined[i] != 0) {
            continue; // only unjoined (not-already-covered) areas need copying
        }
        lv_coord_t x_start = disp_refr->inv_areas[i].x1;
        lv_coord_t x_end = disp_refr->inv_areas[i].x2 + 1;
        lv_coord_t y_start = disp_refr->inv_areas[i].y1;
        lv_coord_t y_end = disp_refr->inv_areas[i].y2 + 1;

        uint32_t copy_bytes_per_line = (uint32_t)(x_end - x_start) * 2;
        uint8_t *from = fb_from + ((size_t)y_start * h_res + x_start) * 2;
        uint8_t *to = fb_to + ((size_t)y_start * h_res + x_start) * 2;
        for (int32_t y = y_start; y < y_end; y++) {
            memcpy(to, from, copy_bytes_per_line);
            from += bytes_per_line;
            to += bytes_per_line;
        }

        uint32_t bytes_to_flush = (uint32_t)(y_end - y_start) * bytes_per_line;
        uint8_t *flush_ptr = fb_to + (size_t)y_start * bytes_per_line;
        Cache_WriteBack_Addr((uint32_t)flush_ptr, bytes_to_flush);
    }
}

// LVGL's touch input-device read callback — called by LVGL's input
// device task on a fixed poll interval to get the current touch state.
// drv: the input device driver LVGL is polling; unused here (this app
// has exactly one touch input device, always &s_indev_drv_tp).
// data: caller-owned (LVGL-owned) struct this function fills in with the
// current touch state; must not be NULL (LVGL never calls this with
// NULL). On return, data->state is LV_INDEV_STATE_PR (pressed) or
// LV_INDEV_STATE_REL (released), and data->point.x/y hold the
// (possibly swapped/inverted, per s_touch_swap_xy/s_touch_inverse_x/y)
// panel coordinates — in [0, s_lcd_width) x [0, s_lcd_height) when a
// press is active, or the last known point when released/no reading is
// available.
// Returns: nothing (void) — matches LVGL's lv_indev_drv_t.read_cb
// signature, which reports "more data pending" via data->continue_reading
// (not used here — this driver never queues more than one point).
static void touchpad_read_cb(lv_indev_drv_t *drv, lv_indev_data_t *data)
{
    (void)drv;
    // Remembers the most recent touch point across calls, in already-
    // transformed panel coordinates (post swap/inversion), so a release
    // event or a failed read can report a sensible last-known point
    // instead of (0,0) — matches Seeed's own touchpad_read()'s behavior.
    // Persists for the life of the program (function-local static).
    static uint16_t last_x = 0, last_y = 0;

    indev_data_t indev_data;
    if (indev_get_major_value(&indev_data) != ESP_OK) {
        // No reading available this tick — report the last known state
        // rather than guessing; matches Seeed's own touchpad_read()'s
        // fallback-to-last-point behavior on a failed read.
        data->state = LV_INDEV_STATE_REL;
        data->point.x = last_x;
        data->point.y = last_y;
        return;
    }

    if (indev_data.pressed) {
        uint16_t x = indev_data.x;
        uint16_t y = indev_data.y;
        // Swap before inverting: INVERSE_X/Y are defined against the
        // panel's own width/height, which only apply post-swap when
        // SWAP_XY is set (matches how ESP-IDF's own touch-panel examples
        // order these two steps).
        if (s_touch_swap_xy) {
            uint16_t tmp = x;
            x = y;
            y = tmp;
        }
        if (s_touch_inverse_x && s_lcd_width > 0) {
            x = s_lcd_width - 1 - x;
        }
        if (s_touch_inverse_y && s_lcd_height > 0) {
            y = s_lcd_height - 1 - y;
        }

        data->state = LV_INDEV_STATE_PR;
        data->point.x = x;
        data->point.y = y;
        last_x = data->point.x;
        last_y = data->point.y;
    } else {
        data->state = LV_INDEV_STATE_REL;
        data->point.x = last_x;
        data->point.y = last_y;
    }
}

// esp_timer periodic callback that advances LVGL's internal tick
// counter — LVGL needs to know how much wall-clock time has passed to
// drive animations/timeouts, and has no OS clock of its own to ask.
// arg: opaque context pointer esp_timer passes through unchanged from
// esp_timer_create()'s registration call; unused here.
// Returns: nothing (void) — advances LVGL's tick by a fixed 2ms per
// call (matching this timer's own 2000us period, set in
// start_lv_tick() below) as its only effect.
static void lv_tick_cb(void *arg)
{
    (void)arg;
    lv_tick_inc(2); // matches this timer's own 2ms period, set below
}

// Creates and starts the periodic esp_timer that drives lv_tick_cb()
// above.
// Takes no arguments.
// Returns: ESP_OK if the timer was created and started successfully, or
// an esp_err_t from esp_timer_create()/esp_timer_start_periodic() on
// failure (e.g. ESP_ERR_NO_MEM if the timer couldn't be allocated).
static esp_err_t start_lv_tick(void)
{
    const esp_timer_create_args_t args = {
        .callback = lv_tick_cb,
        .name = "lv_tick",
        .dispatch_method = ESP_TIMER_TASK,
    };
    esp_timer_handle_t timer;
    esp_err_t err = esp_timer_create(&args, &timer);
    if (err != ESP_OK) {
        return err;
    }
    return esp_timer_start_periodic(timer, 2000); // 2ms, in microseconds
}

// FreeRTOS task entry point that repeatedly pumps LVGL's timer handler
// (which drives rendering, animations, and input-device polling) every
// 10ms, holding display_lvgl_lock() for the duration of each call so no
// other task's LVGL access can interleave with it.
// arg: FreeRTOS task pvParameters; unused (this task needs no
// parameters).
// Returns: nothing — this is a FreeRTOS task entry point; it never
// returns (infinite loop) for the life of the program.
static void lvgl_task(void *arg)
{
    (void)arg;
    while (1) {
        display_lvgl_lock();
        lv_timer_handler();
        display_lvgl_unlock();
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

// See display_init.h for this function's full argument/return-value
// contract.
esp_err_t display_init(void)
{
    s_lvgl_mutex = xSemaphoreCreateMutex();
    if (s_lvgl_mutex == NULL) {
        ESP_LOGE(TAG, "failed to create LVGL mutex");
        return ESP_ERR_NO_MEM;
    }

    esp_err_t err = bsp_board_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "bsp_board_init failed: %s", esp_err_to_name(err));
        return err;
    }

    lv_init();

    const board_res_desc_t *brd = bsp_board_get_description();
    s_touch_swap_xy = brd->TOUCH_PANEL_SWAP_XY;
    // NOT brd->TOUCH_PANEL_INVERSE_X/Y (both false, for this project's
    // CONFIG_LCD_EVB_SCREEN_ROTATION_0) — both forced true instead. X per
    // the same real-hardware testing noted in the doc comment above; Y
    // for the same reason, confirmed separately: after fixing X alone, a
    // tap on the on-screen top-left (history_chart.c's Back button)
    // still registered at the bottom-left instead — X was now correct,
    // Y wasn't.
    s_touch_inverse_x = true;
    s_touch_inverse_y = true;
    s_lcd_width = brd->LCD_WIDTH;
    s_lcd_height = brd->LCD_HEIGHT;

    // Direct mode needs the two hardware frame buffers the RGB panel's
    // DMA actually scans out of (see this file's top doc comment) —
    // full-screen, not a partial slice — rather than a heap-allocated
    // buffer LVGL owns itself.
    void *buf1 = NULL;
    void *buf2 = NULL;
    size_t buffer_pixels = (size_t)brd->LCD_WIDTH * brd->LCD_HEIGHT;
    bsp_lcd_get_frame_buffer(&buf1, &buf2);
    if (buf1 == NULL || buf2 == NULL) {
        ESP_LOGE(TAG, "bsp_lcd_get_frame_buffer returned a NULL buffer");
        return ESP_ERR_NO_MEM;
    }

    // LVGL keeps a pointer into this (via lv_disp_drv_register(), through
    // s_disp_drv.draw_buf) for the life of the program, hence static
    // rather than stack-local — same reasoning as s_disp_drv/
    // s_indev_drv_tp above. Populated once here via
    // lv_disp_draw_buf_init() and never modified directly afterward
    // (LVGL manages buf_act/buf1/buf2 swapping through it internally).
    static lv_disp_draw_buf_t draw_buf;
    lv_disp_draw_buf_init(&draw_buf, buf1, buf2, buffer_pixels);

    lv_disp_drv_init(&s_disp_drv);
    s_disp_drv.hor_res = brd->LCD_WIDTH;
    s_disp_drv.ver_res = brd->LCD_HEIGHT;
    s_disp_drv.flush_cb = disp_flush_cb;
    s_disp_drv.draw_buf = &draw_buf;
    s_disp_drv.direct_mode = 1;
    bsp_lcd_set_cb(flush_ready_cb, NULL);
    bsp_lcd_flush_is_last_register(flush_is_last_cb);
    bsp_lcd_direct_mode_register(direct_mode_copy_cb);
    lv_disp_drv_register(&s_disp_drv);

    if (brd->BSP_INDEV_IS_TP) {
        lv_indev_drv_init(&s_indev_drv_tp);
        s_indev_drv_tp.type = LV_INDEV_TYPE_POINTER;
        s_indev_drv_tp.read_cb = touchpad_read_cb;
        lv_indev_drv_register(&s_indev_drv_tp);
    } else {
        // Shouldn't happen on a real Indicator (it's always
        // touch-capacitive per its own spec) — logged rather than failed
        // outright since a view-only dashboard still has some value.
        ESP_LOGW(TAG, "board reports no touch panel — dashboard will be view-only");
    }

    err = start_lv_tick();
    if (err != ESP_OK) {
        return err;
    }

    xTaskCreate(lvgl_task, "lvgl_task", 4096 * 4, NULL, 5, NULL);
    return ESP_OK;
}

// See display_init.h for this function's full argument/return-value
// contract.
void display_set_theme(app_theme_t theme)
{
    bool dark = (theme == APP_THEME_DARK);

    lv_disp_t *disp = lv_disp_get_default();
    // lv_theme_default_init() reinitializes LVGL's own internal static
    // theme object in place (it isn't a fresh heap allocation per call),
    // so calling this repeatedly — once at boot, then again on every
    // Appearance change — is cheap and doesn't leak. Primary/secondary
    // colors both reuse the same blue palette the history chart's line
    // series (ui/history_chart.c) already uses, for visual consistency;
    // this app has no distinct second accent color to give it instead.
    lv_theme_t *lvgl_theme =
        lv_theme_default_init(disp, lv_palette_main(LV_PALETTE_BLUE), lv_palette_main(LV_PALETTE_BLUE), dark,
                               &sensecap_latin_14); // LV_FONT_DEFAULT plus the translations' accented letters
    lv_disp_set_theme(disp, lvgl_theme);

    // lv_disp_set_theme() alone only affects objects created *after*
    // this call — LVGL computes and caches each object's style at
    // creation time. Without this, the dashboard (created once at boot
    // and never recreated wholesale — see ui/dashboard_tileview.c) and
    // whichever screen is currently on top of it would keep their
    // old-theme colors indefinitely. Passing NULL means "every object
    // using any style," which is what a global theme swap needs.
    lv_obj_report_style_change(NULL);

    s_current_theme = dark ? APP_THEME_DARK : APP_THEME_LIGHT;
}

// See display_init.h for this function's full argument/return-value
// contract.
app_theme_t display_get_theme(void)
{
    return s_current_theme;
}
