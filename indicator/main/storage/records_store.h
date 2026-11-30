#pragma once

#include <stdbool.h>

#include "esp_err.h"
#include "format/day_records.h"
#include "net/sensecap_client.h"

// Persists one summary per complete local day in NVS, so the Records card
// can reach back past what the 24-hour history cache holds. Each refresh
// cycle backfills at most one missing day (three list_telemetry_data
// requests: Air Temperature, Wind Gust, Rain Accumulation), newest first,
// up to RECORDS_STORE_HISTORY_DAYS back; a stored day is never re-fetched.
// A C port of apache/cgi-bin/_records.py / Models/RecordsStore.swift,
// sized for the Indicator: the NVS partition is 24 KB and shared with the
// Wi-Fi provisioning state, so at most RECORDS_STORE_CAPACITY days are
// kept (oldest dropped first) — about 2.9 KB.
//
// Every function here is called from app_main.c's refresh task only,
// except records_store_init() (boot); the card is fed from the
// station_records_t that records_store_compute() returns, not from this
// module's state, so there's no cross-task sharing.

// How far back SenseCAP keeps raw readings, days; backfill stops here.
#define RECORDS_STORE_HISTORY_DAYS 90

// Most days kept in NVS (24 bytes each). Fixed.
#define RECORDS_STORE_CAPACITY 120

// Loads the stored days from NVS (none on first boot or if unreadable).
// Takes no arguments.
// Returns: ESP_OK, or an NVS error (logged; the store then starts empty).
esp_err_t records_store_init(void);

// Fetches and stores the newest missing complete day, if any. Clears the
// store first if `creds` names a different device than the stored days.
// creds: this device's saved credentials; must not be NULL.
// utc_offset_s: seconds east of UTC defining local days.
// Returns: ESP_OK if a day was stored or none was missing; the fetch's
// error otherwise (nothing stored, so it's retried next cycle).
esp_err_t records_store_backfill_one(const sensecap_credentials_t *creds, long utc_offset_s);

// Computes the records across the stored days plus today's running
// summary, built from net/history_cache.h's 24-hour readings.
// utc_offset_s: as above. out: filled in; must not be NULL.
// Returns: nothing (void). out->day_count is 0 until a day has data.
void records_store_compute(long utc_offset_s, station_records_t *out);
