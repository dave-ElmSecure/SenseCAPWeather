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

static const char *TAG = "display_init";

// LVGL v8 driver structs — must outlive display_init() (LVGL keeps
// pointers into them), hence static rather than stack-local.
static lv_disp_drv_t s_disp_drv;
static lv_indev_drv_t s_indev_drv_tp;

// Guards every LVGL call made from outside lvgl_task — see
// display_lvgl_lock()'s doc comment in display_init.h.
static SemaphoreHandle_t s_lvgl_mutex;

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
static bool s_touch_swap_xy;
static bool s_touch_inverse_x;
static bool s_touch_inverse_y;
static uint16_t s_lcd_width;
static uint16_t s_lcd_height;

void display_lvgl_lock(void)
{
    xSemaphoreTake(s_lvgl_mutex, portMAX_DELAY);
}

void display_lvgl_unlock(void)
{
    xSemaphoreGive(s_lvgl_mutex);
}

static bool flush_ready_cb(void *user_ctx)
{
    (void)user_ctx;
    lv_disp_flush_ready(&s_disp_drv);
    return false; // no portYIELD_FROM_ISR needed — see bsp_lcd_set_cb's doc comment
}

static bool flush_is_last_cb(void)
{
    return lv_disp_flush_is_last(&s_disp_drv);
}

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

static void touchpad_read_cb(lv_indev_drv_t *drv, lv_indev_data_t *data)
{
    (void)drv;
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

static void lv_tick_cb(void *arg)
{
    (void)arg;
    lv_tick_inc(2); // matches this timer's own 2ms period, set below
}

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
