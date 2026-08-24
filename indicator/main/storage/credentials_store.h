#pragma once

#include <stdbool.h>
#include "esp_err.h"

// Persists the three secrets this app needs to talk to SenseCAP — the
// device EUI, SenseCAP Application ID, and API Key — in the "nvs" flash
// partition (see ../../partitions.csv). The analog to iOS's
// KeychainStore.swift/CredentialsStore.swift, minus the Keychain: ESP32
// has no secure-enclave-backed credential store, so this is a plain NVS
// namespace like any other persisted setting. Values arrive here via
// net/provisioning.c's local HTTP endpoint (see README.md's "Credential
// provisioning"), never typed on-device.

#define CREDS_DEVICE_EUI_MAX_LEN 32
#define CREDS_API_ID_MAX_LEN 64
#define CREDS_API_KEY_MAX_LEN 128

typedef struct {
    char device_eui[CREDS_DEVICE_EUI_MAX_LEN];
    char api_id[CREDS_API_ID_MAX_LEN];
    char api_key[CREDS_API_KEY_MAX_LEN];
} sensecap_credentials_t;

// Must be called once after nvs_flash_init(), before any other function
// in this file.
esp_err_t credentials_store_init(void);

// Loads previously-saved credentials.
//
// Returns ESP_OK with *out populated, or ESP_ERR_NVS_NOT_FOUND if nothing
// has been provisioned yet (the expected state on a freshly-flashed
// device — callers should fall back to starting provisioning, not treat
// this as a hard error).
esp_err_t credentials_store_load(sensecap_credentials_t *out);

// Persists credentials, overwriting anything previously saved. Called by
// the provisioning HTTP handler once the iOS app pushes a set.
esp_err_t credentials_store_save(const sensecap_credentials_t *creds);

// Erases any saved credentials — the on-device equivalent of iOS's
// "Change Device / Credentials" reset, for a future settings/reset screen.
esp_err_t credentials_store_clear(void);

// True once credentials_store_load() would succeed, without the caller
// needing its own sensecap_credentials_t just to check.
bool credentials_store_has_credentials(void);
