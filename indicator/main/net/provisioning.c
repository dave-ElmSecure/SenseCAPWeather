#include "provisioning.h"

#include <string.h>
#include "esp_http_server.h"
#include "esp_log.h"
#include "mdns.h"
#include "cJSON.h"
#include "../storage/credentials_store.h"

static const char *TAG = "provisioning";

// Matches the service type IndicatorProvisioningClient.swift browses for.
#define MDNS_SERVICE_TYPE "_sensecap-indicator"
#define MDNS_PROTO "_tcp"
#define PROVISIONING_HTTP_PORT 80

static httpd_handle_t s_server = NULL;
static provisioning_complete_cb_t s_on_complete = NULL;

// Request bodies are small (three short strings as JSON) — no need to
// stream; this comfortably covers a real credential set with margin.
#define MAX_BODY_LEN 512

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

static const httpd_uri_t kProvisionUri = {
    .uri = "/provision",
    .method = HTTP_POST,
    .handler = provision_post_handler,
};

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
