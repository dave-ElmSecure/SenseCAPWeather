#include "credentials_store.h"

#include <string.h>
#include "nvs.h"
#include "esp_log.h"

static const char *TAG = "credentials_store";

// Own NVS namespace, separate from the Wi-Fi provisioning manager's own
// state in the same physical "nvs" partition (see ../../partitions.csv).
static const char *NVS_NAMESPACE = "sensecap_creds";

static const char *KEY_DEVICE_EUI = "device_eui";
static const char *KEY_API_ID = "api_id";
static const char *KEY_API_KEY = "api_key";

esp_err_t credentials_store_init(void)
{
    // Nothing to do beyond nvs_flash_init() (called once in app_main.c
    // for the whole app) — kept as its own function so callers don't need
    // to know that detail, and so a future migration/versioning step has
    // somewhere to live.
    return ESP_OK;
}

esp_err_t credentials_store_load(sensecap_credentials_t *out)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle);
    if (err != ESP_OK) {
        // Most common cause: nothing has ever been written to this
        // namespace yet (fresh device) — NVS_NOT_FOUND either way.
        return err;
    }

    memset(out, 0, sizeof(*out));
    size_t len;

    len = sizeof(out->device_eui);
    err = nvs_get_str(handle, KEY_DEVICE_EUI, out->device_eui, &len);
    if (err != ESP_OK) goto done;

    len = sizeof(out->api_id);
    err = nvs_get_str(handle, KEY_API_ID, out->api_id, &len);
    if (err != ESP_OK) goto done;

    len = sizeof(out->api_key);
    err = nvs_get_str(handle, KEY_API_KEY, out->api_key, &len);

done:
    nvs_close(handle);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "credentials_store_load: incomplete/missing record (%s)", esp_err_to_name(err));
    }
    return err;
}

esp_err_t credentials_store_save(const sensecap_credentials_t *creds)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open (readwrite) failed: %s", esp_err_to_name(err));
        return err;
    }

    err = nvs_set_str(handle, KEY_DEVICE_EUI, creds->device_eui);
    if (err == ESP_OK) err = nvs_set_str(handle, KEY_API_ID, creds->api_id);
    if (err == ESP_OK) err = nvs_set_str(handle, KEY_API_KEY, creds->api_key);
    if (err == ESP_OK) err = nvs_commit(handle);

    nvs_close(handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "credentials_store_save failed: %s", esp_err_to_name(err));
    } else {
        ESP_LOGI(TAG, "credentials saved for device_eui=%s", creds->device_eui);
    }
    return err;
}

esp_err_t credentials_store_clear(void)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        return err;
    }
    err = nvs_erase_all(handle);
    if (err == ESP_OK) err = nvs_commit(handle);
    nvs_close(handle);
    return err;
}

bool credentials_store_has_credentials(void)
{
    sensecap_credentials_t creds;
    return credentials_store_load(&creds) == ESP_OK;
}
