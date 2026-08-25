#include "theme_store.h"

#include "nvs.h"
#include "esp_log.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "theme_store";

// Own NVS namespace, separate from every other store's own (same
// physical "nvs" partition — see ../../partitions.csv). Fixed string,
// never changes at runtime.
static const char *NVS_NAMESPACE = "sensecap_theme";

// NVS key under NVS_NAMESPACE that stores the theme (an app_theme_t, as
// an int32). Fixed, never changes at runtime.
static const char *KEY_THEME = "theme";

// See theme_store.h for this function's full argument/return-value
// contract.
esp_err_t theme_store_init(void)
{
    // Nothing to do beyond nvs_flash_init() (called once in app_main.c
    // for the whole app) — kept as its own function so callers don't need
    // to know that detail, and so a future migration/versioning step has
    // somewhere to live. Mirrors credentials_store_init()/
    // unit_preferences_store_init() exactly.
    return ESP_OK;
}

// See theme_store.h for this function's full argument/return-value
// contract.
esp_err_t theme_store_load(app_theme_t *out)
{
    *out = APP_THEME_LIGHT;

    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle);
    if (err != ESP_OK) {
        // Nothing has ever been saved (fresh device, or NVS erased) —
        // *out already holds the default set above, which is exactly
        // the correct behavior here (not an error to propagate).
        return ESP_OK;
    }

    int32_t value = APP_THEME_LIGHT;
    nvs_get_i32(handle, KEY_THEME, &value); // leaves `value` at the default above on any failure
    *out = (app_theme_t)value;

    nvs_close(handle);
    return ESP_OK;
}

// See theme_store.h for this function's full argument/return-value
// contract.
esp_err_t theme_store_save(app_theme_t theme)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open (readwrite) failed: %s", esp_err_to_name(err));
        return err;
    }

    err = nvs_set_i32(handle, KEY_THEME, (int32_t)theme);
    if (err == ESP_OK) err = nvs_commit(handle);

    nvs_close(handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "theme_store_save failed: %s", esp_err_to_name(err));
    } else {
        ESP_LOGI(TAG, "theme saved (theme=%d)", (int)theme);
    }
    return err;
}
