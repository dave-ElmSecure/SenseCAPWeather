#pragma once

#include "esp_err.h"

// Called once a valid credential set has been received and saved to
// storage/credentials_store.c — app_main.c passes a callback that stops
// provisioning and starts the dashboard. Takes no arguments and returns
// nothing; runs on the HTTP server's own task (not lvgl_task) — any LVGL
// calls made from inside it must go through
// display_lvgl_lock()/unlock() (see board/display_init.h).
typedef void (*provisioning_complete_cb_t)(void);

// Advertises this device on the LAN via mDNS as "_sensecap-indicator._tcp"
// and starts a local HTTP server with one endpoint, POST /provision, that
// receives {"device_eui": "...", "api_id": "...", "api_key": "..."} from
// the iOS app's "Add SenseCAP Indicator" flow (see
// ios/WeatherStation/Networking/IndicatorProvisioningClient.swift) and
// writes it to storage/credentials_store.c — see README.md's "Credential
// provisioning" for the full design and why this exists instead of
// on-device text entry.
//
// Must be called after Wi-Fi station mode is connected (mDNS needs the
// station esp_netif up) — see app_main.c's boot sequence.
//
// The HTTP server intentionally has no auth of its own: it's reachable
// only from the local Wi-Fi network the Indicator and phone are both
// already joined to, the same trust boundary WatchConnectivity's
// paired-device channel relies on for the watchOS app (see root
// CLAUDE.md's "Architecture").
//
// on_complete: a provisioning_complete_cb_t to invoke once credentials
// are successfully received and saved, or NULL if the caller doesn't
// need a completion notification (provisioning still starts either way).
// Returns: ESP_OK if mDNS advertisement and the HTTP server both started
// successfully, or an esp_err_t (e.g. from mdns_init()/httpd_start()) if
// either step failed — on failure, mDNS may have started even though the
// HTTP server didn't (or vice versa); call provisioning_stop() to clean
// up either partial state before retrying.
esp_err_t provisioning_start(provisioning_complete_cb_t on_complete);

// Stops the HTTP server and un-registers the mDNS service. Safe to call
// even if provisioning_start() was never called (e.g. the device already
// had saved credentials at boot and skipped provisioning entirely).
// Takes no arguments.
// Returns: ESP_OK always in the current implementation (httpd_stop()'s/
// mdns_service_remove()'s own return values are not currently
// propagated) — kept as esp_err_t so a future revision can surface a
// real failure without an API-breaking signature change.
esp_err_t provisioning_stop(void);
