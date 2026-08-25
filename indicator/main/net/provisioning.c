#include "provisioning.h"

#include <string.h>
#include "esp_http_server.h"
#include "esp_log.h"
#include "mdns.h"
#include "cJSON.h"
#include "../storage/credentials_store.h"

static const char *TAG = "provisioning";

// mDNS service type this device advertises itself as — must exactly
// match the string IndicatorProvisioningClient.swift's NetServiceBrowser
// searches for. Fixed string, never changes at runtime.
#define MDNS_SERVICE_TYPE "_sensecap-indicator"
// mDNS service protocol/transport this device advertises alongside
// MDNS_SERVICE_TYPE. Fixed at "_tcp" (the only protocol this app ever
// uses), never changes at runtime.
#define MDNS_PROTO "_tcp"
// TCP port the local provisioning HTTP server listens on. Fixed at 80
// (plain HTTP, no TLS — see this file's doc comment on the trust
// boundary this relies on instead).
#define PROVISIONING_HTTP_PORT 80

// Handle to the running provisioning HTTP server, or NULL when no server
// is running (before provisioning_start() succeeds, or after
// provisioning_stop()).
static httpd_handle_t s_server = NULL;
// The completion callback passed to the current/most-recent
// provisioning_start() call, or NULL if none was given (or provisioning
// has never been started). Invoked once from provision_post_handler()
// after a valid credential set is saved.
static provisioning_complete_cb_t s_on_complete = NULL;

// Maximum accepted size, in bytes, of a POST /provision request body
// (including the space for provision_post_handler()'s own NUL
// terminator it appends after reading). Request bodies are small (three
// short strings as JSON) — no need to stream; this comfortably covers a
// real credential set with margin. A request whose Content-Length is >=
// this value is rejected outright with HTTP 400 rather than read at all.
#define MAX_BODY_LEN 512

// HTTP handler for POST /provision — receives one JSON object
// {"device_eui": "...", "api_id": "...", "api_key": "..."} from the iOS
// app's pairing flow, saves it via credentials_store_save(), and invokes
// s_on_complete() (if set) on success.
// req: the incoming request, supplied by esp_http_server; must not be
// NULL (esp_http_server never calls a URI handler with one).
// Returns: ESP_OK if a valid credential set was received and saved (an
// "{\"status\":\"ok\"}" response has already been sent to the client at
// that point), or ESP_FAIL if the request was rejected (malformed body,
// missing fields, or a credentials_store_save() failure) — in every
// ESP_FAIL case an appropriate 4xx/5xx error response has already been
// sent to the client before returning, per esp_http_server's handler
// contract.
static esp_err_t provision_post_handler(httpd_req_t *req)
{
    if (req->content_len <= 0 || req->content_len >= MAX_BODY_LEN) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "body too large or empty");
        return ESP_FAIL;
    }

    char body[MAX_BODY_LEN];
    int received = httpd_req_recv(req, body, req->content_len);
    if (received <= 0) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "failed to read body");
        return ESP_FAIL;
    }
    body[received] = '\0';

    cJSON *root = cJSON_Parse(body);
    if (root == NULL) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "malformed JSON");
        return ESP_FAIL;
    }

    const cJSON *device_eui = cJSON_GetObjectItemCaseSensitive(root, "device_eui");
    const cJSON *api_id = cJSON_GetObjectItemCaseSensitive(root, "api_id");
    const cJSON *api_key = cJSON_GetObjectItemCaseSensitive(root, "api_key");
    if (!cJSON_IsString(device_eui) || !cJSON_IsString(api_id) || !cJSON_IsString(api_key)) {
        cJSON_Delete(root);
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "expected {device_eui, api_id, api_key} strings");
        return ESP_FAIL;
    }

    sensecap_credentials_t creds = {0};
    strncpy(creds.device_eui, device_eui->valuestring, sizeof(creds.device_eui) - 1);
    strncpy(creds.api_id, api_id->valuestring, sizeof(creds.api_id) - 1);
    strncpy(creds.api_key, api_key->valuestring, sizeof(creds.api_key) - 1);
    cJSON_Delete(root);

    esp_err_t err = credentials_store_save(&creds);
    if (err != ESP_OK) {
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "failed to save credentials");
        return ESP_FAIL;
    }

    httpd_resp_set_type(req, "application/json");
    httpd_resp_sendstr(req, "{\"status\":\"ok\"}");

    ESP_LOGI(TAG, "credentials received for device_eui=%s", creds.device_eui);
    if (s_on_complete != NULL) {
        s_on_complete();
    }
    return ESP_OK;
}

// esp_http_server URI registration for POST /provision — a fixed,
// compile-time-constant route table entry (this server has exactly one
// route), registered onto s_server in provisioning_start().
static const httpd_uri_t kProvisionUri = {
    .uri = "/provision",
    .method = HTTP_POST,
    .handler = provision_post_handler,
};

// Initializes the mDNS subsystem and advertises this device as
// "SenseCAP Indicator" / "<MDNS_SERVICE_TYPE>.<MDNS_PROTO>.local", so
// IndicatorProvisioningClient.swift's NetServiceBrowser can discover it
// on the local network.
// Takes no arguments. Requires Wi-Fi station mode to already be
// connected (mDNS needs the station esp_netif up) — see
// provisioning_start()'s doc comment.
// Returns: ESP_OK if mDNS initialized and the service was registered
// successfully, or an esp_err_t from mdns_init()/mdns_service_add() on
// failure (mdns_hostname_set()/mdns_instance_name_set() don't return
// failures this function checks — they're best-effort cosmetic settings).
static esp_err_t start_mdns(void)
{
    esp_err_t err = mdns_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "mdns_init failed: %s", esp_err_to_name(err));
        return err;
    }
    mdns_hostname_set("sensecap-indicator");
    mdns_instance_name_set("SenseCAP Indicator");
    return mdns_service_add("SenseCAP Indicator", MDNS_SERVICE_TYPE, MDNS_PROTO, PROVISIONING_HTTP_PORT, NULL, 0);
}

// See provisioning.h for this function's full argument/return-value
// contract.
esp_err_t provisioning_start(provisioning_complete_cb_t on_complete)
{
    s_on_complete = on_complete;

    esp_err_t err = start_mdns();
    if (err != ESP_OK) {
        return err;
    }

    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.server_port = PROVISIONING_HTTP_PORT;
    err = httpd_start(&s_server, &config);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "httpd_start failed: %s", esp_err_to_name(err));
        return err;
    }
    httpd_register_uri_handler(s_server, &kProvisionUri);

    ESP_LOGI(TAG, "advertising as %s.%s.local, listening for POST /provision", MDNS_SERVICE_TYPE, MDNS_PROTO);
    return ESP_OK;
}

// See provisioning.h for this function's full argument/return-value
// contract.
esp_err_t provisioning_stop(void)
{
    if (s_server != NULL) {
        httpd_stop(s_server);
        s_server = NULL;
    }
    mdns_service_remove(MDNS_SERVICE_TYPE, MDNS_PROTO);
    mdns_free();
    return ESP_OK;
}
