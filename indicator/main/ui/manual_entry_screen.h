#pragma once

// Full-screen, on-device credential entry — the second of this app's two
// provisioning mechanisms (see net/provisioning.h for the first, BLE
// pairing). A step-by-step wizard (one field at a time, with Back/Next
// buttons and an `lv_keyboard`) rather than one scrollable form with a
// keyboard docked below it — this device's 480x480 screen has no room
// for five text fields plus a usable on-screen keyboard simultaneously.
// Requested directly, as one of three candidate mechanisms for "a way to
// configure the indicator to get WiFi creds, EUI, etc onto the device"
// (the third, reading a config file from an SD card, was ruled out —
// this exact hardware has no SD interface wired up at all).
//
// Collects, in order: Wi-Fi SSID, Wi-Fi Password (may be left blank for
// an open network), SenseCAP Device EUI, SenseCAP Application ID, and
// SenseCAP API Key. On the final step's "Submit," applies the Wi-Fi
// credentials directly via esp_wifi_set_config()/esp_wifi_start() (which
// persists them into the Wi-Fi driver's own NVS storage, the same
// storage net/provisioning.h's provisioning_is_complete() checks via
// wifi_prov_mgr_is_provisioned()) and saves the SenseCAP credentials via
// storage/credentials_store.h, then invokes the completion callback.

// Called once Wi-Fi credentials have been applied (esp_wifi_start()
// called; the caller should wait for an actual connection the same way
// it would after any other Wi-Fi bring-up — this callback fires as soon
// as the attempt starts, not once it succeeds) and SenseCAP credentials
// have been saved.
typedef void (*manual_entry_complete_cb_t)(void);
// Called if the user backs out of the very first step (Wi-Fi SSID)
// instead of continuing — the caller should typically return to
// ui/provisioning_choice_screen.h.
typedef void (*manual_entry_cancel_cb_t)(void);

// Creates and loads this screen, starting at the first step (Wi-Fi
// SSID).
// on_complete: called once all five fields are collected and applied/
// saved (see this file's own doc comment for exactly what that means);
// must not be NULL.
// on_cancel: called if the user taps Back on the very first step; must
// not be NULL.
// Returns: nothing (void). Must be called from the LVGL task, or with
// display_lvgl_lock() held — it creates LVGL objects directly, with no
// locking of its own.
void manual_entry_screen_show(manual_entry_complete_cb_t on_complete, manual_entry_cancel_cb_t on_cancel);
