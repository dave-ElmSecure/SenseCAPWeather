#pragma once

#include <stdbool.h>

#include "lvgl.h"
#include "format/day_records.h"
#include "format/wind_rose.h"

// The station cards — Sun & Moon, Derived, Records, Wind Rose — as two
// extra swipeable pages after the dashboard's tile pages. Mirrors
// apache/cgi-bin/_dashboard_cards.py and Views/StationCards.swift. The
// Radar card isn't ported: the Indicator has no map tiles or image
// decoding budget for them (see indicator/README.md's "Station cards").

// Everything the cards draw from, snapshotted by app_main.c's refresh
// task and handed to dashboard_tileview_set_cards().
typedef struct {
    // Station position (Sun & Moon, ET₀); the Sun & Moon card is skipped
    // without one.
    bool has_position;
    double latitude, longitude;
    // Seconds east of UTC defining the local day.
    long utc_offset_s;
    // Latest readings for heat index / wind chill.
    bool has_air, has_humidity, has_wind;
    double air_c, humidity, wind_mps;
    // The last 24 hours' air temperature range, °C (degree days, ET₀).
    bool has_temp_range;
    double temp_min_c, temp_max_c;
    // Records from storage/records_store.h (day_count 0 = none yet).
    station_records_t records;
    // The last 24 hours' wind rose (total 0 = no wind data).
    wind_rose_t rose;
} station_cards_data_t;

// Appends the card pages to the tileview, starting at `first_column`.
// Must run on the LVGL task (or with display_lvgl_lock() held).
// tileview: the dashboard's lv_tileview; must not be NULL.
// first_column: the tileview column after the last tile page, ≥ 0.
// data: what to draw; must not be NULL (copied as needed).
// Returns: the number of pages added (0–2; a page with no cards to show
// is skipped).
int station_cards_add_pages(lv_obj_t *tileview, int first_column, const station_cards_data_t *data);
