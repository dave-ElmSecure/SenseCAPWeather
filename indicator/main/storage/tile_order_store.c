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

// NVS key under NVS_NAMESPACE holding the hidden tiles (switched off on
// Settings → Tile Order), comma-joined like KEY_ORDER. Fixed string.
static const char *KEY_HIDDEN = "hidden";

// Capacity of one stored ID, including its NUL — the same bound every tile
// ID already lives under (tile.c's tile_data_t.measurement_id).
#define TILE_ID_MAX SENSECAP_MEASUREMENT_ID_MAX

// Capacity of the comma-joined stored form: every ID at full length plus
// its comma, plus the NUL. ~1.4KB.
#define STORED_MAX (TILE_ORDER_MAX_IDS * TILE_ID_MAX + 1)

// One stored list of tile IDs in memory: ids[0 .. count-1], each
// NUL-terminated; count is in [0, TILE_ORDER_MAX_IDS].
typedef struct {
    char ids[TILE_ORDER_MAX_IDS][TILE_ID_MAX];
    size_t count;
} id_list_t;

// The saved order. Loaded by tile_order_store_init(), rewritten by
// tile_order_save_displayed() and tile_order_reset().
static id_list_t s_order;

// The hidden tiles, in the order they were hidden. Loaded by
// tile_order_store_init(), rewritten by tile_order_set_hidden() and
// tile_order_reset().
static id_list_t s_hidden;

// Scratch buffer for the stored (comma-joined) form, used only while
// loading or saving. static rather than stack-local because of its ~1.4KB
// size; only ever touched from one task at a time (see the header's
// threading note).
static char s_stored[STORED_MAX];

// Replaces one in-memory list by parsing a comma-joined stored string.
// list: the list to fill; must not be NULL.
// stored: NUL-terminated stored form; must not be NULL. Empty entries are
// skipped, IDs too long for TILE_ID_MAX are skipped, and entries past
// TILE_ORDER_MAX_IDS are dropped.
// Returns: nothing (void).
static void parse_stored(id_list_t *list, const char *stored)
{
    list->count = 0;
    const char *start = stored;
    while (*start != '\0' && list->count < TILE_ORDER_MAX_IDS) {
        const char *end = strchr(start, ',');
        size_t len = end != NULL ? (size_t)(end - start) : strlen(start);
        if (len > 0 && len < TILE_ID_MAX) {
            memcpy(list->ids[list->count], start, len);
            list->ids[list->count][len] = '\0';
            list->count++;
        }
        if (end == NULL) {
            break;
        }
        start = end + 1;
    }
}

// Writes one in-memory list to NVS as a comma-joined string (or erases
// its key when the list is empty).
// list: the list to write; must not be NULL.
// key: its NVS key (KEY_ORDER or KEY_HIDDEN); must not be NULL.
// Returns: ESP_OK on success, or the NVS error on failure (logged).
static esp_err_t persist_list(const id_list_t *list, const char *key)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open (readwrite) failed: %s", esp_err_to_name(err));
        return err;
    }

    if (list->count == 0) {
        err = nvs_erase_key(handle, key);
        if (err == ESP_ERR_NVS_NOT_FOUND) {
            err = ESP_OK; // nothing was saved — already the default
        }
    } else {
        size_t used = 0;
        s_stored[0] = '\0';
        for (size_t i = 0; i < list->count; i++) {
            size_t len = strlen(list->ids[i]);
            // Always fits: STORED_MAX allows every ID at full length + a comma.
            if (i > 0) s_stored[used++] = ',';
            memcpy(&s_stored[used], list->ids[i], len);
            used += len;
        }
        s_stored[used] = '\0';
        err = nvs_set_str(handle, key, s_stored);
    }
    if (err == ESP_OK) err = nvs_commit(handle);
    nvs_close(handle);

    if (err != ESP_OK) {
        ESP_LOGE(TAG, "saving tile %s failed: %s", key, esp_err_to_name(err));
    } else {
        ESP_LOGI(TAG, "tile %s saved (%u tile(s))", key, (unsigned)list->count);
    }
    return err;
}

// Writes the saved order to NVS — see persist_list().
// Takes no arguments.
// Returns: persist_list()'s result.
static esp_err_t persist(void)
{
    return persist_list(&s_order, KEY_ORDER);
}

// See tile_order_store.h for this function's full contract.
esp_err_t tile_order_store_init(void)
{
    s_order.count = 0;
    s_hidden.count = 0;
    nvs_handle_t handle;
    if (nvs_open(NVS_NAMESPACE, NVS_READONLY, &handle) != ESP_OK) {
        return ESP_OK; // nothing ever saved — default order, nothing hidden
    }
    size_t len = sizeof(s_stored);
    if (nvs_get_str(handle, KEY_ORDER, s_stored, &len) == ESP_OK) {
        parse_stored(&s_order, s_stored);
    }
    len = sizeof(s_stored);
    if (nvs_get_str(handle, KEY_HIDDEN, s_stored, &len) == ESP_OK) {
        parse_stored(&s_hidden, s_stored);
    }
    nvs_close(handle);
    ESP_LOGI(TAG, "loaded tile order (%u tile(s), %u hidden)", (unsigned)s_order.count, (unsigned)s_hidden.count);
    return ESP_OK;
}

// See tile_order_store.h for this function's full contract.
int tile_order_saved_index(const char *tile_id)
{
    for (size_t i = 0; i < s_order.count; i++) {
        if (strcmp(s_order.ids[i], tile_id) == 0) {
            return (int)i;
        }
    }
    return -1;
}

// See tile_order_store.h for this function's full contract.
bool tile_order_has_custom(void)
{
    return s_order.count > 0;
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
    for (size_t i = 0; i < s_order.count && merged_count < TILE_ORDER_MAX_IDS; i++) {
        bool on_screen = false;
        for (size_t j = 0; j < count; j++) {
            if (strcmp(s_order.ids[i], ids[j]) == 0) {
                on_screen = true;
                break;
            }
        }
        if (!on_screen) {
            strcpy(merged[merged_count++], s_order.ids[i]);
        }
    }

    memcpy(s_order.ids, merged, merged_count * TILE_ID_MAX);
    s_order.count = merged_count;
    return persist();
}

// See tile_order_store.h for this function's full contract.
esp_err_t tile_order_reset(void)
{
    s_order.count = 0;
    s_hidden.count = 0;
    esp_err_t err = persist();
    esp_err_t hidden_err = persist_list(&s_hidden, KEY_HIDDEN);
    return err != ESP_OK ? err : hidden_err;
}

// See tile_order_store.h for this function's full contract.
bool tile_order_is_hidden(const char *tile_id)
{
    for (size_t i = 0; i < s_hidden.count; i++) {
        if (strcmp(s_hidden.ids[i], tile_id) == 0) {
            return true;
        }
    }
    return false;
}

// See tile_order_store.h for this function's full contract.
bool tile_order_has_hidden(void)
{
    return s_hidden.count > 0;
}

// See tile_order_store.h for this function's full contract.
esp_err_t tile_order_set_hidden(const char *tile_id, bool hidden)
{
    if (strlen(tile_id) >= TILE_ID_MAX) {
        return ESP_ERR_INVALID_ARG;
    }
    // Drop it first (wherever it is), then append it again if hiding — so
    // it's listed at most once either way.
    size_t kept = 0;
    for (size_t i = 0; i < s_hidden.count; i++) {
        if (strcmp(s_hidden.ids[i], tile_id) != 0) {
            if (kept != i) strcpy(s_hidden.ids[kept], s_hidden.ids[i]);
            kept++;
        }
    }
    s_hidden.count = kept;
    if (hidden && s_hidden.count < TILE_ORDER_MAX_IDS) {
        strcpy(s_hidden.ids[s_hidden.count++], tile_id);
    }
    return persist_list(&s_hidden, KEY_HIDDEN);
}
