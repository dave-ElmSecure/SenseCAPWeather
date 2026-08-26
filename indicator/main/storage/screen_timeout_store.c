#include "screen_timeout_store.h"

#include "nvs.h"
#include "esp_log.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "screen_timeout_store";

// Own NVS namespace, separate from every other store's own (same
// physical "nvs" partition — see ../../partitions.csv). Fixed string,
// never changes at runtime.
static const char *NVS_NAMESPACE = "sensecap_idle";

// NVS key under NVS_NAMESPACE that stores the timeout (a
// screen_timeout_t, as an int32). Fixed, never changes at runtime.
static const char *KEY_TIMEOUT = "timeout";

// See screen_timeout_store.h for this function's full argument/
// return-value contract.
esp_err_t screen_timeout_store_init(void)
{
    // Nothing to do beyond nvs_flash_init() (called once in app_main.c
    // for the whole app) — kept as its own function so callers don't need
    // to know that detail, and so a future migration/versioning step has
    // somewhere to live. Mirrors theme_store_init() exactly.
    return ESP_OK;
}

// See screen_timeout_store.h for this function's full argument/
// return-value contract.
esp_err_t screen_timeout_store_load(screen_timeout_t *out)
{
    *out = SCREEN_TIMEOUT_10S;

    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle);
    if (err != ESP_OK) {
        // Nothing has ever been saved (fresh device, or NVS erased) —
        // *out already holds the default set above, which is exactly
        // the correct behavior here (not an error to propagate).
        return ESP_OK;
    }

    int32_t value = SCREEN_TIMEOUT_10S;
    nvs_get_i32(handle, KEY_TIMEOUT, &value); // leaves `value` at the default above on any failure
    *out = (screen_timeout_t)value;

    nvs_close(handle);
    return ESP_OK;
}

// See screen_timeout_store.h for this function's full argument/
// return-value contract.
esp_err_t screen_timeout_store_save(screen_timeout_t timeout)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open (readwrite) failed: %s", esp_err_to_name(err));
        return err;
    }

    err = nvs_set_i32(handle, KEY_TIMEOUT, (int32_t)timeout);
    if (err == ESP_OK) err = nvs_commit(handle);

    nvs_close(handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "screen_timeout_store_save failed: %s", esp_err_to_name(err));
    } else {
        ESP_LOGI(TAG, "screen timeout saved (timeout=%d)", (int)timeout);
    }
    return err;
}
