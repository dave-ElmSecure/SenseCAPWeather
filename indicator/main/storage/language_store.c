#include "language_store.h"

#include "nvs.h"
#include "esp_log.h"

// ESP_LOG tag for every log line this file emits. Fixed string.
static const char *TAG = "language_store";

// Own NVS namespace, separate from every other store's (same physical
// "nvs" partition — see ../../partitions.csv). Fixed string.
static const char *NVS_NAMESPACE = "sensecap_lang";

// NVS key under NVS_NAMESPACE holding the language tag string (at most
// "pt-BR" plus NUL). Fixed string.
static const char *KEY_LANGUAGE = "language";

// See language_store.h for this function's full argument/return-value
// contract.
esp_err_t language_store_load(i18n_lang_t *out)
{
    *out = I18N_EN;

    nvs_handle_t handle;
    if (nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle) != ESP_OK) {
        return ESP_OK; // nothing saved yet (fresh device, or NVS erased): English
    }
    char tag[8]; // "pt-BR" is the longest tag, 5 chars + NUL
    size_t length = sizeof(tag);
    if (nvs_get_str(handle, KEY_LANGUAGE, tag, &length) == ESP_OK) {
        *out = i18n_lang_from_tag(tag);
    }
    nvs_close(handle);
    return ESP_OK;
}

// See language_store.h for this function's full argument/return-value
// contract.
esp_err_t language_store_save(i18n_lang_t lang)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open (readwrite) failed: %s", esp_err_to_name(err));
        return err;
    }
    err = nvs_set_str(handle, KEY_LANGUAGE, i18n_lang_tag(lang));
    if (err == ESP_OK) err = nvs_commit(handle);
    nvs_close(handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "language_store_save failed: %s", esp_err_to_name(err));
    } else {
        ESP_LOGI(TAG, "language saved (%s)", i18n_lang_tag(lang));
    }
    return err;
}
