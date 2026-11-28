#include "tile_order_store.h"

#include <string.h>
#include "nvs.h"
#include "esp_log.h"
#include "../net/sensecap_client.h"

// ESP_LOG tag for every log line this file emits. Fixed string.
static const char *TAG = "tile_order_store";

// Own NVS namespace, separate from every other store's (same physical
// "nvs" partition — see ../../partitions.csv). Fixed string.
static const char *NVS_NAMESPACE = "sensecap_order";

// NVS key under NVS_NAMESPACE holding the order as comma-joined tile IDs.
// Fixed string.
static const char *KEY_ORDER = "order";

// Capacity of one stored ID, including its NUL — the same bound every tile
// ID already lives under (tile.c's tile_data_t.measurement_id).
#define TILE_ID_MAX SENSECAP_MEASUREMENT_ID_MAX

// Capacity of the comma-joined stored form: every ID at full length plus
// its comma, plus the NUL. ~1.4KB.
#define STORED_MAX (TILE_ORDER_MAX_IDS * TILE_ID_MAX + 1)

// The saved order in memory: s_ids[0 .. s_count-1], each NUL-terminated.
// Loaded by tile_order_store_init(), rewritten by tile_order_save_displayed()
// and tile_order_reset(). s_count is in [0, TILE_ORDER_MAX_IDS].
static char s_ids[TILE_ORDER_MAX_IDS][TILE_ID_MAX];
static size_t s_count = 0;

// Scratch buffer for the stored (comma-joined) form, used only while
// loading or saving. static rather than stack-local because of its ~1.4KB
// size; only ever touched from one task at a time (see the header's
// threading note).
static char s_stored[STORED_MAX];

// Replaces the in-memory order by parsing a comma-joined stored string.
// stored: NUL-terminated stored form; must not be NULL. Empty entries are
// skipped, IDs too long for TILE_ID_MAX are skipped, and entries past
// TILE_ORDER_MAX_IDS are dropped.
// Returns: nothing (void).
static void parse_stored(const char *stored)
{
    s_count = 0;
    const char *start = stored;
    while (*start != '\0' && s_count < TILE_ORDER_MAX_IDS) {
        const char *end = strchr(start, ',');
        size_t len = end != NULL ? (size_t)(end - start) : strlen(start);
        if (len > 0 && len < TILE_ID_MAX) {
            memcpy(s_ids[s_count], start, len);
            s_ids[s_count][len] = '\0';
            s_count++;
        }
        if (end == NULL) {
            break;
        }
        start = end + 1;
    }
}

// Writes the in-memory order to NVS as a comma-joined string (or erases
// the key when the order is empty).
// Takes no arguments.
// Returns: ESP_OK on success, or the NVS error on failure (logged).
static esp_err_t persist(void)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open (readwrite) failed: %s", esp_err_to_name(err));
        return err;
    }

    if (s_count == 0) {
        err = nvs_erase_key(handle, KEY_ORDER);
        if (err == ESP_ERR_NVS_NOT_FOUND) {
            err = ESP_OK; // nothing was saved — already the default order
        }
    } else {
        size_t used = 0;
        s_stored[0] = '\0';
        for (size_t i = 0; i < s_count; i++) {
            size_t len = strlen(s_ids[i]);
            // Always fits: STORED_MAX allows every ID at full length + a comma.
            if (i > 0) s_stored[used++] = ',';
            memcpy(&s_stored[used], s_ids[i], len);
            used += len;
        }
        s_stored[used] = '\0';
        err = nvs_set_str(handle, KEY_ORDER, s_stored);
    }
    if (err == ESP_OK) err = nvs_commit(handle);
    nvs_close(handle);

    if (err != ESP_OK) {
        ESP_LOGE(TAG, "saving tile order failed: %s", esp_err_to_name(err));
    } else {
        ESP_LOGI(TAG, "tile order saved (%u tile(s))", (unsigned)s_count);
    }
    return err;
}

// See tile_order_store.h for this function's full contract.
esp_err_t tile_order_store_init(void)
{
    s_count = 0;
    nvs_handle_t handle;
    if (nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle) != ESP_OK) {
        return ESP_OK; // nothing ever saved — default order
    }
    size_t len = sizeof(s_stored);
    if (nvs_get_str(handle, KEY_ORDER, s_stored, &len) == ESP_OK) {
        parse_stored(s_stored);
    }
    nvs_close(handle);
    ESP_LOGI(TAG, "loaded tile order (%u tile(s))", (unsigned)s_count);
    return ESP_OK;
}

// See tile_order_store.h for this function's full contract.
int tile_order_saved_index(const char *tile_id)
{
    for (size_t i = 0; i < s_count; i++) {
        if (strcmp(s_ids[i], tile_id) == 0) {
            return (int)i;
        }
    }
    return -1;
}

// See tile_order_store.h for this function's full contract.
bool tile_order_has_custom(void)
{
    return s_count > 0;
}

// See tile_order_store.h for this function's full contract.
esp_err_t tile_order_save_displayed(const char *const *ids, size_t count)
{
    // Built in a separate array, since the previous order is still needed
    // to append the IDs that aren't on screen.
    static char merged[TILE_ORDER_MAX_IDS][TILE_ID_MAX];
    size_t merged_count = 0;

    for (size_t i = 0; i < count && merged_count < TILE_ORDER_MAX_IDS; i++) {
        if (strlen(ids[i]) < TILE_ID_MAX) {
            strcpy(merged[merged_count++], ids[i]);
        }
    }
    for (size_t i = 0; i < s_count && merged_count < TILE_ORDER_MAX_IDS; i++) {
        bool on_screen = false;
        for (size_t j = 0; j < count; j++) {
            if (strcmp(s_ids[i], ids[j]) == 0) {
                on_screen = true;
                break;
            }
        }
        if (!on_screen) {
            strcpy(merged[merged_count++], s_ids[i]);
        }
    }

    memcpy(s_ids, merged, merged_count * TILE_ID_MAX);
    s_count = merged_count;
    return persist();
}

// See tile_order_store.h for this function's full contract.
esp_err_t tile_order_reset(void)
{
    s_count = 0;
    return persist();
}
