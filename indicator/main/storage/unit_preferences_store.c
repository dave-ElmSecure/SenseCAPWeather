#include "unit_preferences_store.h"

#include "nvs.h"
#include "esp_log.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "unit_preferences_store";

// Own NVS namespace, separate from credentials_store.c's own (and from
// the Wi-Fi provisioning manager's) — same physical "nvs" partition (see
// ../../partitions.csv). Fixed string, never changes at runtime.
static const char *NVS_NAMESPACE = "sensecap_units";

// NVS key under NVS_NAMESPACE that stores the temperature field (an
// unit_temperature_t, as an int32). Fixed, never changes at runtime.
static const char *KEY_TEMPERATURE = "temperature";
// NVS key under NVS_NAMESPACE that stores the pressure field (an
// unit_pressure_t, as an int32). Fixed, never changes at runtime.
static const char *KEY_PRESSURE = "pressure";
// NVS key under NVS_NAMESPACE that stores the speed field (an
// unit_speed_t, as an int32). Fixed, never changes at runtime.
static const char *KEY_SPEED = "speed";

// This app's default display units — matches
// UnitPreferenceKeys.defaultTemperature/defaultPressure/defaultSpeed in
// ios/SenseCAP_Weather/Formatting/UnitPreferences.swift exactly, so a
// freshly-flashed device (or one where NVS was erased) looks the same as
// this app's original single-unit behavior (before this feature
// existed). Fixed; only ever read, never modified.
static const unit_preferences_t kDefaultPreferences = {
    .temperature = UNIT_TEMPERATURE_FAHRENHEIT,
    .pressure = UNIT_PRESSURE_INHG,
    .speed = UNIT_SPEED_KNOTS,
};

// See unit_preferences_store.h for this function's full argument/
// return-value contract.
esp_err_t unit_preferences_store_init(void)
{
    // Nothing to do beyond nvs_flash_init() (called once in app_main.c
    // for the whole app) — kept as its own function so callers don't need
    // to know that detail, and so a future migration/versioning step has
    // somewhere to live. Mirrors credentials_store_init() exactly.
    return ESP_OK;
}

// Reads one int32-backed field from an already-open NVS handle, falling
// back to `default_value` if the key doesn't exist yet
// (ESP_ERR_NVS_NOT_FOUND) or any other read error occurs — every field
// in this store is independently defaultable, unlike credentials_store's
// all-or-nothing record.
// handle: an already-open NVS handle for NVS_NAMESPACE; must be valid.
// key: NUL-terminated NVS key to read; must not be NULL.
// default_value: value to return if the key isn't present/readable. Any
// int32_t value.
// Returns: the stored value on success, or default_value on any failure
// (this function has no way to report which happened — callers that
// need to distinguish "read a real value" from "used the default" would
// need nvs_get_i32() directly instead).
static int32_t load_field(nvs_handle_t handle, const char *key, int32_t default_value)
{
    int32_t value = default_value;
    nvs_get_i32(handle, key, &value); // leaves `value` untouched (still default_value) on any failure
    return value;
}

// See unit_preferences_store.h for this function's full argument/
// return-value contract.
esp_err_t unit_preferences_store_load(unit_preferences_t *out)
{
    *out = kDefaultPreferences;

    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle);
    if (err != ESP_OK) {
        // Nothing has ever been saved (fresh device, or NVS erased) —
        // *out already holds the defaults set above, which is exactly
        // the correct behavior here (not an error to propagate).
        return ESP_OK;
    }

    out->temperature = (unit_temperature_t)load_field(handle, KEY_TEMPERATURE, kDefaultPreferences.temperature);
    out->pressure = (unit_pressure_t)load_field(handle, KEY_PRESSURE, kDefaultPreferences.pressure);
    out->speed = (unit_speed_t)load_field(handle, KEY_SPEED, kDefaultPreferences.speed);

    nvs_close(handle);
    return ESP_OK;
}

// See unit_preferences_store.h for this function's full argument/
// return-value contract.
esp_err_t unit_preferences_store_save(const unit_preferences_t *prefs)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open (readwrite) failed: %s", esp_err_to_name(err));
        return err;
    }

    err = nvs_set_i32(handle, KEY_TEMPERATURE, (int32_t)prefs->temperature);
    if (err == ESP_OK) err = nvs_set_i32(handle, KEY_PRESSURE, (int32_t)prefs->pressure);
    if (err == ESP_OK) err = nvs_set_i32(handle, KEY_SPEED, (int32_t)prefs->speed);
    if (err == ESP_OK) err = nvs_commit(handle);

    nvs_close(handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "unit_preferences_store_save failed: %s", esp_err_to_name(err));
    } else {
        ESP_LOGI(TAG, "unit preferences saved (temperature=%d, pressure=%d, speed=%d)",
                 (int)prefs->temperature, (int)prefs->pressure, (int)prefs->speed);
    }
    return err;
}
