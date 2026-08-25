#pragma once

#include <stdbool.h>
#include "lvgl.h"
#include "../storage/credentials_store.h"

// Full-screen line chart of the last 24 hours for one tile's history —
// mirrors HistoryChartView.swift, minus the smoothing curve and the
// 7d/30d range picker (see sensecap_client.h's fetch_history doc comment
// for why it was dropped). The Y-axis scale's labels (5 of them, real
// min-to-max value span) are converted into the user's currently-selected
// display unit, same as ui/tile.h's tiles — see format/unit_preferences.h
// and ui/settings_screen.h; every other measurement's axis renders in
// SenseCAP's/Open-Meteo's own raw unit. See history_chart.c's
// apply_result_cb() doc comment for how the labels are derived from the
// chart's internal 0-1000 normalized plot (which itself is unaffected by
// unit conversion — every conversion here is a linear scale/offset, so
// the normalized curve's shape is identical regardless of display unit).
// No X-axis (time) scale is shown, by design.

// Supplies the credentials/device-position this file needs to fetch data,
// without every history_chart_show() call site having to pass them
// through — call once after credentials are loaded/provisioned (see
// app_main.c). has_position/latitude/longitude come from
// sensecap_client_fetch_device_info(), same source the Air Quality tile
// itself uses.
//
// creds: pointer to this device's saved SenseCAP credentials; must not
// be NULL. Copied by value into this file's own static storage, so the
// caller's struct need not outlive this call.
// has_position: whether the station has a registered SenseCAP position
// on file. When false, latitude/longitude are ignored and opening the
// Air Quality chart later fails fast (ESP_ERR_NOT_FOUND) rather than
// attempting a request with no coordinates.
// latitude: degrees, valid range [-90, 90]; only meaningful when
// has_position is true.
// longitude: degrees, valid range [-180, 180]; only meaningful when
// has_position is true.
// Returns: nothing (void).
void history_chart_set_context(const sensecap_credentials_t *creds, bool has_position, double latitude, double longitude);

// Creates and loads a new full-screen chart for `measurement_id` (a real
// SenseCAP measurement_id, or the "air_quality" sentinel — see tile.h),
// showing the last 24 hours, and kicks off an async fetch for it. The
// screen's back button (top-left) returns to the dashboard tileview.
// Network fetches run on a dedicated FreeRTOS task and marshal their
// result back onto the LVGL task via lv_async_call — LVGL objects must
// only ever be touched from the LVGL task itself.
//
// measurement_id: NUL-terminated SenseCAP measurement_id string (e.g.
// "4097") or the "air_quality" sentinel; must not be NULL. Must be
// SENSECAP_MEASUREMENT_ID_MAX - 1 characters or fewer (longer values are
// truncated). Must be called from the LVGL task (it creates/loads LVGL
// objects directly, with no locking of its own) — dashboard_tileview.c's
// tile-tap handler, which runs inside an LVGL event callback, satisfies
// this.
// Returns: nothing (void) — the screen is created and loaded
// synchronously; the underlying data fetch completes asynchronously
// afterward (see start_fetch()/fetch_task()/apply_result_cb() in the .c
// file).
void history_chart_show(const char *measurement_id);
