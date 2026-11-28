#include "backlight.h"

#include <stdbool.h>
#include "driver/ledc.h"
#include "esp_log.h"

// ESP_LOG tag for this file. Fixed string.
static const char *TAG = "backlight";

// The backlight's GPIO — the BSP's GPIO_LCD_BL for the SenseCAP Indicator
// (components/bsp/src/boards/sensecap_indicator_board.c). Active high.
#define BACKLIGHT_GPIO 45

// LEDC resources used — timer 0 / channel 0 in low-speed mode, as in
// Seeed's indicator_openai example. Free on this board: the BSP's
// bsp_led_init() (which would claim channels 0–2) is commented out for
// the Indicator.
#define BACKLIGHT_TIMER LEDC_TIMER_0
#define BACKLIGHT_CHANNEL LEDC_CHANNEL_0
#define BACKLIGHT_SPEED_MODE LEDC_LOW_SPEED_MODE

// PWM resolution and frequency: 13 bits at 5 kHz, again matching Seeed's
// example (well above visible flicker, within LEDC's limits at 13 bits).
#define BACKLIGHT_RESOLUTION LEDC_TIMER_13_BIT
#define BACKLIGHT_FREQUENCY_HZ 5000

// Largest duty value at BACKLIGHT_RESOLUTION: 2^13 - 1 = 8191 (full on).
#define BACKLIGHT_MAX_DUTY ((1u << 13) - 1)

// Whether backlight_init() succeeded — backlight_set_percent() is a no-op
// otherwise.
static bool s_ready = false;

// See backlight.h for this function's full contract.
esp_err_t backlight_init(void)
{
    ledc_timer_config_t timer = {
        .speed_mode = BACKLIGHT_SPEED_MODE,
        .timer_num = BACKLIGHT_TIMER,
        .duty_resolution = BACKLIGHT_RESOLUTION,
        .freq_hz = BACKLIGHT_FREQUENCY_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    esp_err_t err = ledc_timer_config(&timer);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ledc_timer_config failed: %s", esp_err_to_name(err));
        return err;
    }
    ledc_channel_config_t channel = {
        .gpio_num = BACKLIGHT_GPIO,
        .speed_mode = BACKLIGHT_SPEED_MODE,
        .channel = BACKLIGHT_CHANNEL,
        .intr_type = LEDC_INTR_DISABLE,
        .timer_sel = BACKLIGHT_TIMER,
        .duty = BACKLIGHT_MAX_DUTY,
        .hpoint = 0,
    };
    err = ledc_channel_config(&channel);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ledc_channel_config failed: %s", esp_err_to_name(err));
        return err;
    }
    s_ready = true;
    return ESP_OK;
}

// See backlight.h for this function's full contract.
void backlight_set_percent(uint8_t percent)
{
    if (!s_ready) {
        return;
    }
    if (percent < 1) percent = 1;
    if (percent > 100) percent = 100;
    uint32_t duty = (BACKLIGHT_MAX_DUTY * (uint32_t)percent) / 100;
    ledc_set_duty(BACKLIGHT_SPEED_MODE, BACKLIGHT_CHANNEL, duty);
    ledc_update_duty(BACKLIGHT_SPEED_MODE, BACKLIGHT_CHANNEL);
}
