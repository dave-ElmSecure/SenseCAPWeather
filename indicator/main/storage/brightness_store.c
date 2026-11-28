#include "brightness_store.h"

#include "nvs.h"
#include "esp_log.h"

// ESP_LOG tag for this file. Fixed string.
static const char *TAG = "brightness_store";

// This store's own NVS namespace (≤15 chars). Fixed string.
static const char *NVS_NAMESPACE = "sensecap_bright";

// NVS keys for the brightness and night-dimming choices (u8 each). Fixed.
static const char *KEY_LEVEL = "level";
static const char *KEY_NIGHT = "night";

// Backlight percentage for each brightness_level_t, indexed by its value.
static const int BRIGHTNESS_PERCENT[] = {25, 50, 75, 100};

// See brightness_store.h for this function's full contract.
esp_err_t brightness_store_init(void)
{
    return ESP_OK;
}

// See brightness_store.h for this function's full contract.
esp_err_t brightness_store_load(brightness_level_t *out_level, night_dim_t *out_night)
{
    *out_level = BRIGHTNESS_100;
    *out_night = NIGHT_DIM_OFF;
    nvs_handle_t handle;
    if (nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle) != ESP_OK) {
        return ESP_OK; // nothing saved yet
    }
    uint8_t value;
    if (nvs_get_u8(handle, KEY_LEVEL, &value) == ESP_OK && value <= BRIGHTNESS_100) {
        *out_level = (brightness_level_t)value;
    }
    if (nvs_get_u8(handle, KEY_NIGHT, &value) == ESP_OK && value <= NIGHT_DIM_11PM_7AM) {
        *out_night = (night_dim_t)value;
    }
    nvs_close(handle);
    return ESP_OK;
}

// Saves one u8 under this store's namespace.
// key: the NVS key; must not be NULL.
// value: the value to save.
// Returns: ESP_OK, or the NVS error (logged).
static esp_err_t save_u8(const char *key, uint8_t value)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err == ESP_OK) {
        err = nvs_set_u8(handle, key, value);
        if (err == ESP_OK) err = nvs_commit(handle);
        nvs_close(handle);
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "saving %s failed: %s", key, esp_err_to_name(err));
    }
    return err;
}

// See brightness_store.h for this function's full contract.
esp_err_t brightness_store_save_level(brightness_level_t level)
{
    return save_u8(KEY_LEVEL, (uint8_t)level);
}

// See brightness_store.h for this function's full contract.
esp_err_t brightness_store_save_night(night_dim_t night)
{
    return save_u8(KEY_NIGHT, (uint8_t)night);
}

// See brightness_store.h for this function's full contract.
int brightness_level_percent(brightness_level_t level)
{
    return (unsigned)level <= BRIGHTNESS_100 ? BRIGHTNESS_PERCENT[level] : 100;
}
