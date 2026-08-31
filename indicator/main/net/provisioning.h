#pragma once

#include <stdbool.h>
#include "esp_err.h"

// BLE-based Wi-Fi + SenseCAP credential provisioning, using ESP-IDF's
// own `wifi_provisioning` component (BLE/GATT transport, via NimBLE) —
// requested directly as one of two mechanisms for "a way to configure
// the indicator to get WiFi creds, EUI, etc onto the device" (the other
// being ui/manual_entry_screen.h's on-screen form; a third option, an SD
// card, was ruled out — this exact hardware's board descriptor has no SD
// interface wired up at all, confirmed in Seeed's own bsp source).
//
// Replaces this file's original design: a plain mDNS + local HTTP
// endpoint that only ever carried SenseCAP credentials (device_eui,
// api_id, api_key) and required Wi-Fi to already be connected by some
// other means first (see indicator/README.md's "Fixed after first
// hardware test" history and git history for that design, if it's ever
// worth reviving). That design could never actually solve "get Wi-Fi
// credentials onto the device" — mDNS needs an IP address, which is
// exactly the thing not yet configured. This one can, because BLE
// doesn't need Wi-Fi at all: the phone connects directly over Bluetooth,
// the ESP-IDF `wifi_provisioning` component handles the secure handshake
// and Wi-Fi credential exchange, and this file adds one custom
// protocomm endpoint ("custom-data") alongside it to carry the SenseCAP
// device_eui/api_id/api_key in the same session — one pairing delivers
// everything the device needs.
//
// On the phone side, this needs a client that speaks Espressif's BLE
// provisioning protocol (protocomm: a security handshake plus a small
// protobuf-based command set) — this project uses Espressif's own
// ESPProvision SDK for that (see
// ios/SenseCAP_Weather/Networking/IndicatorProvisioningClient.swift), a
// deliberate, documented exception to this repo's usual "Apple
// frameworks only, no third-party packages" rule for iOS/macOS (see root
// CLAUDE.md) — hand-rolling protocomm's protobuf/security-handshake
// layer from scratch was judged not worth the risk for what Espressif
// already maintains as the reference implementation of their own
// protocol.

// Called once both Wi-Fi (ESP-IDF's own Wi-Fi driver, which persists
// received STA credentials into NVS itself — see
// provisioning_is_complete()) and SenseCAP credentials (via
// storage/credentials_store.h, delivered through this file's custom
// protocomm endpoint) have been received — app_main.c passes a callback
// that starts the dashboard. Takes no arguments and returns nothing;
// fires from inside the `wifi_provisioning` component's own event
// handling, not lvgl_task — any LVGL calls made from inside it must go
// through display_lvgl_lock()/unlock() (see board/display_init.h).
typedef void (*provisioning_complete_cb_t)(void);

// True if this device already has everything it needs to skip
// provisioning entirely and connect straight to the dashboard: real Wi-Fi
// station credentials already persisted by the Wi-Fi driver itself (see
// wifi_prov_mgr_is_provisioned() — this reflects actual received
// credentials, not this app's old Kconfig-baked-in SSID/password stand-in,
// which no longer exists), AND SenseCAP credentials already saved via
// storage/credentials_store.h.
// Takes no arguments.
// Returns: true if both are present, false if either is missing (in
// which case app_main.c shows ui/provisioning_choice_screen.h instead of
// starting the dashboard).
bool provisioning_is_complete(void);

// Starts BLE-based provisioning: initializes the `wifi_provisioning`
// component with the BLE/NimBLE transport, registers this file's custom
// "custom-data" protocomm endpoint for SenseCAP credentials, and begins
// advertising over BLE as "PROV_XXXXXX" (the last 3 bytes of this
// device's own Wi-Fi station MAC address, hex-encoded — matches
// Espressif's own wifi_prov_mgr example convention, and lets
// IndicatorProvisioningClient.swift's BLE scan distinguish multiple
// nearby Indicators). Security is WIFI_PROV_SECURITY_1 (X25519 key
// exchange + a fixed proof-of-possession string) — a simple, "trust the
// local Bluetooth range" security level, not a production-grade secret;
// consistent with this app's existing local-HTTP-endpoint precedent
// (also no real auth, relying on physical/RF proximity as the trust
// boundary — see root CLAUDE.md's "Architecture").
//
// Must be called after esp_wifi_init() (the manager configures the Wi-Fi
// driver itself once credentials arrive) — see app_main.c's boot
// sequence. Must NOT be called if provisioning_is_complete() is already
// true — starting a fresh BLE provisioning session would pointlessly
// prompt for credentials this device already has.
//
// on_complete: a provisioning_complete_cb_t to invoke once both Wi-Fi
// and SenseCAP credentials have been received and the device has
// successfully connected to the configured Wi-Fi network; must not be
// NULL (unlike this file's HTTP-based predecessor, there is no
// meaningful "start provisioning but don't care when it finishes" case
// here — app_main.c always needs to know when to start the dashboard).
// Returns: ESP_OK if the provisioning manager initialized and the BLE
// service started successfully, or an esp_err_t (e.g. from
// wifi_prov_mgr_init()/wifi_prov_mgr_start_provisioning()) on failure.
esp_err_t provisioning_start_ble(provisioning_complete_cb_t on_complete);
