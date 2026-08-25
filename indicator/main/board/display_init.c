#include "display_init.h"

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_log.h"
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

void display_lvgl_lock(void)
{
    xSemaphoreTake(s_lvgl_mutex, portMAX_DELAY);
}

void display_lvgl_unlock(void)
{
    xSemaphoreGive(s_lvgl_mutex);
}

// Partial draw buffer, this many display rows tall — plenty for a
// dashboard that redraws a handful of times a minute, not a video; avoids
// needing the RGB-panel double-frame-buffer path
// (bsp_lcd_get_frame_buffer/CONFIG_LCD_LVGL_DIRECT_MODE) that Seeed's own
// lv_port.c uses for tear-free full-framerate UI, which this app has no
// need for.
#define DRAW_BUFFER_ROWS 40

static bool flush_ready_cb(void *user_ctx)
{
    (void)user_ctx;
    lv_disp_flush_ready(&s_disp_drv);
    return false; // no portYIELD_FROM_ISR needed — see bsp_lcd_set_cb's doc comment
}

static void disp_flush_cb(lv_disp_drv_t *drv, const lv_area_t *area, lv_color_t *color_p)
{
    (void)drv;
    // x2/y2 are inclusive in LVGL's lv_area_t but exclusive in
    // bsp_lcd_flush()'s contract — mirrors Seeed's own lv_port.c disp_flush().
    bsp_lcd_flush(area->x1, area->y1, area->x2 + 1, area->y2 + 1, (const void *)color_p);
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
        data->state = LV_INDEV_STATE_PR;
        data->point.x = indev_data.x;
        data->point.y = indev_data.y;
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

    static lv_disp_draw_buf_t draw_buf;
    size_t buffer_pixels = (size_t)brd->LCD_WIDTH * DRAW_BUFFER_ROWS;
    lv_color_t *buf1 = heap_caps_malloc(buffer_pixels * sizeof(lv_color_t), MALLOC_CAP_SPIRAM);
    if (buf1 == NULL) {
        ESP_LOGE(TAG, "failed to allocate %u-pixel LVGL draw buffer", (unsigned)buffer_pixels);
        return ESP_ERR_NO_MEM;
    }
    lv_disp_draw_buf_init(&draw_buf, buf1, NULL, buffer_pixels);

    lv_disp_drv_init(&s_disp_drv);
    s_disp_drv.hor_res = brd->LCD_WIDTH;
    s_disp_drv.ver_res = brd->LCD_HEIGHT;
    s_disp_drv.flush_cb = disp_flush_cb;
    s_disp_drv.draw_buf = &draw_buf;
    bsp_lcd_set_cb(flush_ready_cb, NULL);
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
