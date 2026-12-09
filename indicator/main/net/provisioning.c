#include "provisioning.h"

#include <string.h>
#include "esp_wifi.h"
#include "esp_log.h"
#include "cJSON.h"
#include "wifi_provisioning/manager.h"
#include "wifi_provisioning/scheme_ble.h"
#include "../storage/credentials_store.h"
#include "storage/language_store.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "provisioning";

// Name of the custom protocomm endpoint this file adds alongside
// `wifi_provisioning`'s own built-in Wi-Fi-credential endpoints — the
// BLE client (IndicatorProvisioningClient.swift) must send SenseCAP
// credentials to this endpoint name specifically, before calling its
// Wi-Fi-provision step (see this file's own doc comment on why that
// ordering matters: once Wi-Fi provisioning finishes, the whole
// protocomm service — this endpoint included — is torn down). Fixed
// string, never changes at runtime.
#define CUSTOM_ENDPOINT_NAME "sensecap-creds"

// Proof-of-possession string required to establish a WIFI_PROV_SECURITY_1
// session with this device. Meaning/range: any non-empty string the BLE
// client must present to complete the X25519-based secure handshake — a
// basic access-control gate, not a cryptographic secret meant to survive
// public disclosure (this literal value is compiled into every unit and
// visible to anyone reading this source). Consistent with this app's
// existing local-HTTP-endpoint precedent (see root CLAUDE.md's
// "Architecture" — the same "physical/RF proximity is the real trust
// boundary" reasoning applies here: an attacker within BLE range of a
// device already sitting on someone's desk has bigger problems to
// exploit than a shared PoP string). Fixed, not user-configurable.
#define PROVISIONING_POP "abcd1234"

// Maximum accepted size, in bytes, of the JSON blob the BLE client sends
// to CUSTOM_ENDPOINT_NAME (including room for the NUL terminator this
// file appends before parsing). Same reasoning/sizing as the old
// HTTP-based endpoint's own MAX_BODY_LEN: three short strings as JSON
// never come close to this, so there's no need to stream.
#define MAX_CUSTOM_DATA_LEN 512

// The completion callback passed to provisioning_start_ble(), or NULL if
// provisioning has never been started this boot. Invoked once from
// prov_event_handler() on WIFI_PROV_END (Wi-Fi successfully connected —
// see provisioning_start_ble()'s doc comment for the SenseCAP-credential
// ordering assumption this relies on).
static provisioning_complete_cb_t s_on_complete = NULL;

// Handler for CUSTOM_ENDPOINT_NAME — receives one JSON object
// {"device_eui": "...", "api_id": "...", "api_key": "..."} from the BLE
// client over the already-established secure protocomm session, and
// saves it via credentials_store_save(). Same JSON shape and parsing
// logic this file's now-removed HTTP-based predecessor used, just over a
// different transport.
// session_id: protocomm's session identifier; unused (this handler
// doesn't need to distinguish between concurrent sessions — this device
// only ever provisions one phone at a time in practice).
// inbuf/inlen: the raw request bytes (this file's own choice to
// interpret as UTF-8 JSON — protocomm imposes no format of its own,
// per its own doc comment on protocomm_req_handler_t); inbuf may be NULL
// if inlen is 0 (an empty request).
// outbuf/outlen: this function allocates *outbuf on the heap (protocomm
// frees it after sending, per protocomm_req_handler_t's own contract)
// with a short ASCII status string, and sets *outlen to its length
// including the NUL terminator.
// priv_data: the user_ctx passed to wifi_prov_mgr_endpoint_register();
// unused (always NULL — this handler needs no context beyond
// credentials_store.h's own global state).
// Returns: ESP_OK if a response was successfully allocated and written
// to *outbuf/*outlen (regardless of whether the credentials themselves
// were valid — a rejection is still a successful protocol exchange, just
// with an "ERROR" response body), or ESP_ERR_NO_MEM if the response
// buffer itself couldn't be allocated.
static esp_err_t custom_prov_data_handler(uint32_t session_id, const uint8_t *inbuf, ssize_t inlen, uint8_t **outbuf,
                                           ssize_t *outlen, void *priv_data)
{
    (void)session_id;
    (void)priv_data;

    const char *response = "ERROR";

    if (inbuf != NULL && inlen > 0 && inlen < MAX_CUSTOM_DATA_LEN) {
        char body[MAX_CUSTOM_DATA_LEN];
        memcpy(body, inbuf, (size_t)inlen);
        body[inlen] = '\0';

        cJSON *root = cJSON_Parse(body);
        if (root != NULL) {
            const cJSON *device_eui = cJSON_GetObjectItemCaseSensitive(root, "device_eui");
            const cJSON *api_id = cJSON_GetObjectItemCaseSensitive(root, "api_id");
            const cJSON *api_key = cJSON_GetObjectItemCaseSensitive(root, "api_key");
            if (cJSON_IsString(device_eui) && cJSON_IsString(api_id) && cJSON_IsString(api_key)) {
                sensecap_credentials_t creds = {0};
                strncpy(creds.device_eui, device_eui->valuestring, sizeof(creds.device_eui) - 1);
                strncpy(creds.api_id, api_id->valuestring, sizeof(creds.api_id) - 1);
                strncpy(creds.api_key, api_key->valuestring, sizeof(creds.api_key) - 1);
                if (credentials_store_save(&creds) == ESP_OK) {
                    ESP_LOGI(TAG, "SenseCAP credentials received over BLE for device_eui=%s", creds.device_eui);
                    response = "SUCCESS";
                    // Optional: the phone app's language (e.g. "fr", "pt-BR"), which
                    // the Indicator adopts since it has no language setting of its
                    // own. Older app builds don't send it; the device then keeps
                    // whatever language it already had (English by default).
                    const cJSON *language = cJSON_GetObjectItemCaseSensitive(root, "language");
                    if (cJSON_IsString(language)) {
                        i18n_lang_t lang = i18n_lang_from_tag(language->valuestring);
                        language_store_save(lang);
                        i18n_set_language(lang);
                    }
                } else {
                    ESP_LOGE(TAG, "failed to save SenseCAP credentials received over BLE");
                }
            } else {
                ESP_LOGE(TAG, "malformed BLE custom-data payload: expected {device_eui, api_id, api_key} strings");
            }
            cJSON_Delete(root);
        } else {
            ESP_LOGE(TAG, "malformed BLE custom-data payload: not valid JSON");
        }
    } else {
        ESP_LOGE(TAG, "BLE custom-data payload empty or too large (%d bytes)", (int)inlen);
    }

    *outbuf = (uint8_t *)strdup(response);
    if (*outbuf == NULL) {
        return ESP_ERR_NO_MEM;
    }
    *outlen = (ssize_t)strlen(response) + 1; // +1 for the NUL terminator
    return ESP_OK;
}

// esp_event handler for WIFI_PROV_EVENT, PROTOCOMM_TRANSPORT_BLE_EVENT,
// and PROTOCOMM_SECURITY_SESSION_EVENT — logs the provisioning session's
// progress, and on WIFI_PROV_END (Wi-Fi successfully connected using the
// credentials just received) tears down the provisioning manager and
// invokes s_on_complete().
// arg/event_data: standard esp_event_handler_t parameters; event_data's
// meaning depends on event_id (see the switch below — only
// WIFI_PROV_CRED_RECV and WIFI_PROV_CRED_FAIL carry a payload this
// handler reads).
// event_base/event_id: one of WIFI_PROV_EVENT, PROTOCOMM_TRANSPORT_BLE_EVENT,
// or PROTOCOMM_SECURITY_SESSION_EVENT, per this handler's triple
// registration in provisioning_start_ble() — any other base/id
// combination is silently ignored.
// Returns: nothing (void) — matches esp_event_handler_t's signature.
static void prov_event_handler(void *arg, esp_event_base_t event_base, int32_t event_id, void *event_data)
{
    (void)arg;

    if (event_base == WIFI_PROV_EVENT) {
        switch (event_id) {
        case WIFI_PROV_START:
            ESP_LOGI(TAG, "BLE provisioning session started");
            break;
        case WIFI_PROV_CRED_RECV: {
            wifi_sta_config_t *sta_cfg = (wifi_sta_config_t *)event_data;
            ESP_LOGI(TAG, "received Wi-Fi credentials over BLE for SSID \"%s\"", (const char *)sta_cfg->ssid);
            break;
        }
        case WIFI_PROV_CRED_FAIL: {
            wifi_prov_sta_fail_reason_t *reason = (wifi_prov_sta_fail_reason_t *)event_data;
            ESP_LOGE(TAG, "Wi-Fi provisioning failed: %s",
                     *reason == WIFI_PROV_STA_AUTH_ERROR ? "authentication failed" : "access point not found");
            break;
        }
        case WIFI_PROV_CRED_SUCCESS:
            ESP_LOGI(TAG, "Wi-Fi credentials verified, connected successfully");
            break;
        case WIFI_PROV_END:
            // The `wifi_provisioning` component stops and tears down its
            // own protocomm service (this file's CUSTOM_ENDPOINT_NAME
            // included) right after this event fires, so
            // wifi_prov_mgr_deinit() here just releases the manager's
            // own remaining resources — see provisioning_start_ble()'s
            // doc comment on why the BLE client must send SenseCAP
            // credentials before triggering this.
            wifi_prov_mgr_deinit();
            if (s_on_complete != NULL) {
                s_on_complete();
            }
            break;
        default:
            break;
        }
    } else if (event_base == PROTOCOMM_TRANSPORT_BLE_EVENT) {
        switch (event_id) {
        case PROTOCOMM_TRANSPORT_BLE_CONNECTED:
            ESP_LOGI(TAG, "BLE transport: phone connected");
            break;
        case PROTOCOMM_TRANSPORT_BLE_DISCONNECTED:
            ESP_LOGI(TAG, "BLE transport: phone disconnected");
            break;
        default:
            break;
        }
    } else if (event_base == PROTOCOMM_SECURITY_SESSION_EVENT) {
        switch (event_id) {
        case PROTOCOMM_SECURITY_SESSION_SETUP_OK:
            ESP_LOGI(TAG, "BLE secure session established");
            break;
        case PROTOCOMM_SECURITY_SESSION_INVALID_SECURITY_PARAMS:
            ESP_LOGE(TAG, "BLE secure session failed: invalid security parameters");
            break;
        case PROTOCOMM_SECURITY_SESSION_CREDENTIALS_MISMATCH:
            ESP_LOGE(TAG, "BLE secure session failed: proof-of-possession mismatch");
            break;
        default:
            break;
        }
    }
}

// Builds this device's BLE advertised name/service name: "PROV_" followed
// by the last 3 bytes of its own Wi-Fi station MAC address, hex-encoded
// — matches ESP-IDF's own wifi_prov_mgr example convention, and lets
// IndicatorProvisioningClient.swift's BLE scan distinguish multiple
// nearby Indicators from each other.
// out: caller-owned buffer the NUL-terminated name is written into; must
// not be NULL, and must have room for at least out_size bytes.
// out_size: capacity of `out` in bytes; every call site in this file
// passes 16, comfortably large enough for "PROV_XXXXXX" (11 chars) plus
// the NUL.
// Returns: nothing (void).
static void build_service_name(char *out, size_t out_size)
{
    uint8_t mac[6] = {0};
    esp_wifi_get_mac(WIFI_IF_STA, mac);
    snprintf(out, out_size, "PROV_%02X%02X%02X", mac[3], mac[4], mac[5]);
}

// See provisioning.h for this function's full argument/return-value
// contract.
//
// Uses WIFI_PROV_EVENT_HANDLER_NONE here, deliberately NOT
// WIFI_PROV_SCHEME_BLE_EVENT_HANDLER_FREE_BTDM (the handler
// provisioning_start_ble() uses for its own, real provisioning session) —
// a real, reproduced-on-hardware bug taught why. FREE_BTDM calls
// esp_bt_controller_mem_release() on every wifi_prov_mgr_deinit(), and
// that call is one-way per boot (ESP-IDF's own doc comment on it: "the
// mode of the controller in this and future initialisation cannot use
// the mode released by this API"). Since this function always deinits
// again immediately after checking, using FREE_BTDM here permanently
// destroyed the BT controller's memory before provisioning_start_ble()
// ever got a chance to actually use it — every subsequent "Pair with
// Phone" tap crashed deep inside esp_bt_controller_init() (Guru
// Meditation Error, LoadProhibited) with no indication at this call site
// of what had gone wrong minutes earlier. WIFI_PROV_EVENT_HANDLER_NONE
// leaves the controller machinery untouched, so a later real
// provisioning_start_ble() call still gets a pristine BT controller to
// initialize.
bool provisioning_is_complete(void)
{
    wifi_prov_mgr_config_t config = {
        .scheme = wifi_prov_scheme_ble,
        .scheme_event_handler = WIFI_PROV_EVENT_HANDLER_NONE,
    };
    if (wifi_prov_mgr_init(config) != ESP_OK) {
        // Can't even check — treat as "not provisioned" so app_main.c
        // falls back to showing the provisioning choice screen rather
        // than assuming success it couldn't verify.
        return false;
    }

    bool wifi_provisioned = false;
    wifi_prov_mgr_is_provisioned(&wifi_provisioned);
    wifi_prov_mgr_deinit(); // always deinit here — provisioning_start_ble() does its own fresh init if needed

    return wifi_provisioned && credentials_store_has_credentials();
}

// See provisioning.h for this function's full argument/return-value
// contract.
esp_err_t provisioning_start_ble(provisioning_complete_cb_t on_complete)
{
    s_on_complete = on_complete;

    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_PROV_EVENT, ESP_EVENT_ANY_ID, &prov_event_handler, NULL));
    ESP_ERROR_CHECK(
        esp_event_handler_register(PROTOCOMM_TRANSPORT_BLE_EVENT, ESP_EVENT_ANY_ID, &prov_event_handler, NULL));
    ESP_ERROR_CHECK(
        esp_event_handler_register(PROTOCOMM_SECURITY_SESSION_EVENT, ESP_EVENT_ANY_ID, &prov_event_handler, NULL));

    wifi_prov_mgr_config_t config = {
        .scheme = wifi_prov_scheme_ble,
        .scheme_event_handler = WIFI_PROV_SCHEME_BLE_EVENT_HANDLER_FREE_BTDM,
    };
    esp_err_t err = wifi_prov_mgr_init(config);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "wifi_prov_mgr_init failed: %s", esp_err_to_name(err));
        return err;
    }

    err = wifi_prov_mgr_endpoint_create(CUSTOM_ENDPOINT_NAME);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "wifi_prov_mgr_endpoint_create failed: %s", esp_err_to_name(err));
        wifi_prov_mgr_deinit();
        return err;
    }

    char service_name[16];
    build_service_name(service_name, sizeof(service_name));

    err = wifi_prov_mgr_start_provisioning(WIFI_PROV_SECURITY_1, (const void *)PROVISIONING_POP, service_name, NULL);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "wifi_prov_mgr_start_provisioning failed: %s", esp_err_to_name(err));
        wifi_prov_mgr_deinit();
        return err;
    }

    // Must be called after wifi_prov_mgr_start_provisioning() — see
    // wifi_prov_mgr_endpoint_register()'s own doc comment.
    wifi_prov_mgr_endpoint_register(CUSTOM_ENDPOINT_NAME, custom_prov_data_handler, NULL);

    ESP_LOGI(TAG, "BLE provisioning started, advertising as \"%s\" (PoP required)", service_name);
    return ESP_OK;
}
