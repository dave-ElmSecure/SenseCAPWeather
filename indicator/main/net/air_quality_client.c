#include "air_quality_client.h"

#include <stdio.h>
#include <string.h>
#include "esp_http_client.h"
#include "esp_crt_bundle.h"
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "cJSON.h"
#include "http_time.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "air_quality_client";

// Mirrors AirQualityClient.swift's `host`. Fixed string; every request
// in this file is built by appending a query string to this.
static const char *HOST = "https://air-quality-api.open-meteo.com/v1/air-quality";

// Size in bytes of the heap_caps_malloc()'d buffer each fetch function
// below reads its raw HTTP response body into. Meaning/range: A real
// measured 30d/past_days=31 hourly history response ran ~17.3KB —
// just over this buffer's original 16KB (same class of truncation bug as
// sensecap_client.c's RESPONSE_BUF_SIZE — see its doc comment). Sized
// with real measured size plus headroom, not guessed. Allocated from
// PSRAM per call rather than a `static` array for the same reason
// documented on sensecap_client.c's RESPONSE_BUF_SIZE — a `static`
// buffer this size in internal DRAM starved mbedTLS's own connection
// buffers for whichever HTTPS request happened next. A response that
// would exceed this is silently truncated by http_event_handler() below.
#define RESPONSE_BUF_SIZE 24576

// Growable-response bookkeeping passed as user_data to
// esp_http_client's event handler while a request is in flight. Same
// shape/purpose as sensecap_client.c's own response_ctx_t (duplicated
// here rather than shared, matching this repo's no-shared-code-between-
// clients convention — see root CLAUDE.md's "Architecture").
typedef struct {
    // Destination buffer response bytes are copied into as they arrive.
    // Owned by the caller of perform_get(); this struct never allocates
    // or frees it.
    char *buf;
    // Total capacity of `buf` in bytes, including room for the trailing
    // NUL http_event_handler() appends.
    size_t buf_size;
    // Number of response bytes written into `buf` so far (0..buf_size-1).
    size_t len;
} response_ctx_t;

// esp_http_client event callback — accumulates response body bytes into
// the response_ctx_t passed as this request's user_data, appending a NUL
// terminator after each chunk. Same behavior as sensecap_client.c's own
// http_event_handler() — see its doc comment for the full contract
// (evt/evt->user_data expectations, truncation behavior, return value).
static esp_err_t http_event_handler(esp_http_client_event_t *evt)
{
    response_ctx_t *ctx = (response_ctx_t *)evt->user_data;
    if (evt->event_id == HTTP_EVENT_ON_DATA && ctx != NULL) {
        size_t remaining = ctx->buf_size - ctx->len - 1;
        size_t to_copy = (size_t)evt->data_len < remaining ? (size_t)evt->data_len : remaining;
        if (to_copy > 0) {
            memcpy(ctx->buf + ctx->len, evt->data, to_copy);
            ctx->len += to_copy;
            ctx->buf[ctx->len] = '\0';
        }
    }
    return ESP_OK;
}

// Performs one GET request against `url`, returning the raw response
// body in `resp_buf`. Open-Meteo's API is read-only/query-string-based,
// so unlike sensecap_client.c's perform_request() this never needs a
// POST body or an Authorization header (Open-Meteo requires no API key).
// url: NUL-terminated full request URL (scheme + host + path + query);
// must not be NULL.
// resp_buf: caller-owned buffer the raw response body is written into
// (NUL-terminated on return); must not be NULL, and must have room for
// at least resp_buf_size bytes.
// resp_buf_size: capacity of resp_buf in bytes, including room for the
// trailing NUL; every call site in this file passes RESPONSE_BUF_SIZE.
// Returns: ESP_OK if the request completed and the server responded with
// HTTP 200 (resp_buf holds the response body); ESP_FAIL if
// esp_http_client_init() returned NULL, or the server responded with any
// non-200 status; or another esp_err_t (e.g. ESP_ERR_HTTP_CONNECT) if the
// request itself couldn't be performed.
static esp_err_t perform_get(const char *url, char *resp_buf, size_t resp_buf_size)
{
    response_ctx_t ctx = {.buf = resp_buf, .buf_size = resp_buf_size, .len = 0};
    resp_buf[0] = '\0';

    esp_http_client_config_t config = {
        .url = url,
        .method = HTTP_METHOD_GET,
        .event_handler = http_event_handler,
        .user_data = &ctx,
        .timeout_ms = 15000,
        .crt_bundle_attach = esp_crt_bundle_attach,
    };
    esp_http_client_handle_t client = esp_http_client_init(&config);
    if (client == NULL) {
        return ESP_FAIL;
    }
    esp_http_client_set_header(client, "Accept", "application/json");

    esp_err_t err = esp_http_client_perform(client);
    int status = esp_http_client_get_status_code(client);
    esp_http_client_cleanup(client);

    if (err != ESP_OK) {
        ESP_LOGE(TAG, "request to %s failed: %s", url, esp_err_to_name(err));
        return err;
    }
    if (status != 200) {
        ESP_LOGE(TAG, "request to %s returned HTTP %d", url, status);
        return ESP_FAIL;
    }
    return ESP_OK;
}

// See air_quality_client.h for this function's full argument/return-value
// contract.
esp_err_t air_quality_client_fetch_current(double latitude, double longitude, air_quality_reading_t *out)
{
    memset(out, 0, sizeof(*out));
    out->pm2_5 = -1;
    out->pm10 = -1;

    char url[256];
    snprintf(url, sizeof(url), "%s?latitude=%f&longitude=%f&current=us_aqi,pm2_5,pm10", HOST, latitude, longitude);

    char *resp_buf = heap_caps_malloc(RESPONSE_BUF_SIZE, MALLOC_CAP_SPIRAM);
    if (resp_buf == NULL) {
        ESP_LOGE(TAG, "failed to allocate %u-byte PSRAM response buffer", (unsigned)RESPONSE_BUF_SIZE);
        return ESP_ERR_NO_MEM;
    }

    esp_err_t err = perform_get(url, resp_buf, RESPONSE_BUF_SIZE);
    if (err != ESP_OK) {
        heap_caps_free(resp_buf);
        return err;
    }

    cJSON *root = cJSON_Parse(resp_buf);
    heap_caps_free(resp_buf);
    if (root == NULL) {
        return ESP_ERR_INVALID_RESPONSE;
    }

    const cJSON *current = cJSON_GetObjectItemCaseSensitive(root, "current");
    const cJSON *aqi = cJSON_GetObjectItemCaseSensitive(current, "us_aqi");
    const cJSON *time_field = cJSON_GetObjectItemCaseSensitive(current, "time");
    if (!cJSON_IsNumber(aqi) || !cJSON_IsString(time_field)) {
        cJSON_Delete(root);
        return ESP_ERR_INVALID_RESPONSE;
    }
    out->aqi = aqi->valueint;
    out->time = http_time_parse_open_meteo(time_field->valuestring);

    const cJSON *pm2_5 = cJSON_GetObjectItemCaseSensitive(current, "pm2_5");
    if (cJSON_IsNumber(pm2_5)) {
        out->pm2_5 = pm2_5->valuedouble;
    }
    const cJSON *pm10 = cJSON_GetObjectItemCaseSensitive(current, "pm10");
    if (cJSON_IsNumber(pm10)) {
        out->pm10 = pm10->valuedouble;
    }

    cJSON_Delete(root);
    return ESP_OK;
}

// See air_quality_client.h for this function's full argument/return-value
// contract.
esp_err_t air_quality_client_fetch_utc_offset_seconds(double latitude, double longitude, long *out_offset_seconds)
{
    char url[192];
    // `current=us_aqi` is the smallest data field Open-Meteo's schema
    // will accept — this request only cares about the top-level
    // `utc_offset_seconds` field the `timezone=auto` parameter causes
    // Open-Meteo to include in every response, not the AQI value itself.
    snprintf(url, sizeof(url), "%s?latitude=%f&longitude=%f&current=us_aqi&timezone=auto", HOST, latitude,
             longitude);

    char *resp_buf = heap_caps_malloc(RESPONSE_BUF_SIZE, MALLOC_CAP_SPIRAM);
    if (resp_buf == NULL) {
        ESP_LOGE(TAG, "failed to allocate %u-byte PSRAM response buffer", (unsigned)RESPONSE_BUF_SIZE);
        return ESP_ERR_NO_MEM;
    }

    esp_err_t err = perform_get(url, resp_buf, RESPONSE_BUF_SIZE);
    if (err != ESP_OK) {
        heap_caps_free(resp_buf);
        return err;
    }

    cJSON *root = cJSON_Parse(resp_buf);
    heap_caps_free(resp_buf);
    if (root == NULL) {
        return ESP_ERR_INVALID_RESPONSE;
    }

    const cJSON *offset = cJSON_GetObjectItemCaseSensitive(root, "utc_offset_seconds");
    if (!cJSON_IsNumber(offset)) {
        cJSON_Delete(root);
        return ESP_ERR_INVALID_RESPONSE;
    }
    *out_offset_seconds = (long)offset->valuedouble;

    cJSON_Delete(root);
    return ESP_OK;
}

// Fixed 24h lookback — this used to be one of three presets (24h/7d/30d,
// mirroring AirQualityClient.swift's historyWindow(for:)), but 7d and 30d
// never worked reliably on this device and were dropped rather than left
// in as unreachable, undiagnosed dead code — see sensecap_client.h's
// fetch_history doc comment and indicator/README.md's "History is 24h only".
//
// Lookback window, in seconds, used to trim Open-Meteo's returned hourly
// points down to exactly the last 24h (see the `point_time < start`
// check below). Fixed at 24 * 3600 = 86400 (24 hours); not
// user-configurable.
#define HISTORY_SPAN_SECONDS (24L * 3600L)
// Value sent as Open-Meteo's `past_days` query parameter, requesting
// hourly data starting 2 days before today. Fixed at 2 (not 1) so the
// request comfortably covers a full rolling 24h window regardless of
// what time of day "now" falls at — the code below then trims the
// response down to exactly HISTORY_SPAN_SECONDS via the point_time
// checks. Not user-configurable.
#define HISTORY_PAST_DAYS 2

// See air_quality_client.h for this function's full argument/return-value
// contract.
esp_err_t air_quality_client_fetch_history(double latitude, double longitude,
                                            sensecap_history_point_t *out_points,
                                            size_t max_points,
                                            size_t *out_count)
{
    *out_count = 0;

    char url[320];
    snprintf(url, sizeof(url),
             "%s?latitude=%f&longitude=%f&hourly=us_aqi&past_days=%d&forecast_days=1&timezone=UTC",
             HOST, latitude, longitude, HISTORY_PAST_DAYS);

    char *resp_buf = heap_caps_malloc(RESPONSE_BUF_SIZE, MALLOC_CAP_SPIRAM);
    if (resp_buf == NULL) {
        ESP_LOGE(TAG, "failed to allocate %u-byte PSRAM response buffer", (unsigned)RESPONSE_BUF_SIZE);
        return ESP_ERR_NO_MEM;
    }

    esp_err_t err = perform_get(url, resp_buf, RESPONSE_BUF_SIZE);
    if (err != ESP_OK) {
        heap_caps_free(resp_buf);
        return err;
    }

    cJSON *root = cJSON_Parse(resp_buf);
    heap_caps_free(resp_buf);
    if (root == NULL) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    const cJSON *hourly = cJSON_GetObjectItemCaseSensitive(root, "hourly");
    const cJSON *times = cJSON_GetObjectItemCaseSensitive(hourly, "time");
    const cJSON *values = cJSON_GetObjectItemCaseSensitive(hourly, "us_aqi");
    if (!cJSON_IsArray(times) || !cJSON_IsArray(values)) {
        cJSON_Delete(root);
        return ESP_ERR_INVALID_RESPONSE;
    }

    time_t now = time(NULL);
    time_t start = now - HISTORY_SPAN_SECONDS;

    int count = cJSON_GetArraySize(times);
    int value_count = cJSON_GetArraySize(values);
    for (int i = 0; i < count && i < value_count && *out_count < max_points; i++) {
        const cJSON *time_item = cJSON_GetArrayItem(times, i);
        const cJSON *value_item = cJSON_GetArrayItem(values, i);
        if (!cJSON_IsString(time_item) || !cJSON_IsNumber(value_item)) {
            continue;
        }
        time_t point_time = http_time_parse_open_meteo(time_item->valuestring);
        if (point_time < start || point_time > now) {
            continue; // trims to exactly the requested window, matching AirQualityClient.swift
        }
        out_points[*out_count].time = point_time;
        out_points[*out_count].value = value_item->valuedouble;
        (*out_count)++;
    }

    cJSON_Delete(root);
    // Open-Meteo already returns hourly points in ascending time order, so
    // no re-sort is needed here (unlike sensecap_client.c's
    // list_telemetry_data, whose series-of-series shape doesn't guarantee it).
    return ESP_OK;
}
