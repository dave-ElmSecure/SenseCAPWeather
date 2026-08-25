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

// Maximum length in bytes (including the terminating NUL) of a stored
// device_eui string. SenseCAP EUIs are 16 hex characters, so this leaves
// generous headroom; a longer value passed to credentials_store_save()
// is silently truncated to CREDS_DEVICE_EUI_MAX_LEN - 1 characters by the
// strncpy() call in provisioning.c's handler.
#define CREDS_DEVICE_EUI_MAX_LEN 32
// Maximum length in bytes (including the terminating NUL) of a stored
// SenseCAP Application ID string. Truncation behavior on overflow: same
// as CREDS_DEVICE_EUI_MAX_LEN above.
#define CREDS_API_ID_MAX_LEN 64
// Maximum length in bytes (including the terminating NUL) of a stored
// SenseCAP API Key string. Truncation behavior on overflow: same as
// CREDS_DEVICE_EUI_MAX_LEN above.
#define CREDS_API_KEY_MAX_LEN 128

typedef struct {
    // NUL-terminated SenseCAP device EUI (e.g. "2CF7F1C072300173"), at
    // most CREDS_DEVICE_EUI_MAX_LEN - 1 characters plus the NUL. Empty
    // string if never set.
    char device_eui[CREDS_DEVICE_EUI_MAX_LEN];
    // NUL-terminated SenseCAP Application ID, at most
    // CREDS_API_ID_MAX_LEN - 1 characters plus the NUL. Empty string if
    // never set.
    char api_id[CREDS_API_ID_MAX_LEN];
    // NUL-terminated SenseCAP API Key, at most CREDS_API_KEY_MAX_LEN - 1
    // characters plus the NUL. Empty string if never set.
    char api_key[CREDS_API_KEY_MAX_LEN];
} sensecap_credentials_t;

// One-time setup for this module. Must be called exactly once after
// nvs_flash_init(), before any other function in this file.
// Takes no arguments.
// Returns: ESP_OK always in the current implementation (there is nothing
// this function can currently fail to do), kept as esp_err_t so a future
// migration/versioning step has somewhere to report failure from.
esp_err_t credentials_store_init(void);

// Loads previously-saved credentials from NVS.
// out: pointer to a caller-owned sensecap_credentials_t to fill in on
// success. Must not be NULL. Left in a partially-written, indeterminate
// state on failure (not necessarily zeroed) — callers should not read
// *out unless this returns ESP_OK.
//
// Returns ESP_OK with *out populated, or ESP_ERR_NVS_NOT_FOUND if nothing
// has been provisioned yet (the expected state on a freshly-flashed
// device — callers should fall back to starting provisioning, not treat
// this as a hard error), or another esp_err_t (e.g. an NVS read error) on
// an unexpected failure.
esp_err_t credentials_store_load(sensecap_credentials_t *out);

// Persists credentials, overwriting anything previously saved. Called by
// the provisioning HTTP handler once the iOS app pushes a set.
// creds: pointer to the credential set to save; its three string fields
// are expected to already be NUL-terminated and within their
// CREDS_*_MAX_LEN limits (the struct's own field sizes enforce this by
// construction). Must not be NULL.
// Returns: ESP_OK on success, or an esp_err_t (e.g. ESP_ERR_NVS_* on an
// NVS open/write/commit failure) if any part of the save didn't complete
// — on failure, some fields may have been written and others not
// (partial write is possible; this function doesn't roll back on error).
esp_err_t credentials_store_save(const sensecap_credentials_t *creds);

// Erases any saved credentials — the on-device equivalent of iOS's
// "Change Device / Credentials" reset, for a future settings/reset screen.
// Takes no arguments.
// Returns: ESP_OK on success (including the case where the namespace
// didn't exist because nothing was ever saved), or an esp_err_t on an
// NVS-level failure.
esp_err_t credentials_store_clear(void);

// True once credentials_store_load() would succeed, without the caller
// needing its own sensecap_credentials_t just to check.
// Takes no arguments.
// Returns: true if a complete credential set is currently stored (a
// subsequent credentials_store_load() call would return ESP_OK), false
// otherwise (nothing stored yet, or an incomplete/corrupt record).
bool credentials_store_has_credentials(void);
