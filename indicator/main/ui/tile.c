#include "tile.h"

#include <stdio.h>
#include <string.h>
#include "../format/measurement.h"
#include "../format/unit_conversion.h"
#include "../format/unit_preferences.h"

// Per-tile state stashed in the container's user_data, freed on
// LV_EVENT_DELETE — dashboard_tileview.c reads measurement_id back out of
// this (via tile_measurement_id()) to know which reading a tap/history
// request is for.
typedef struct {
    // The measurement_id this tile was created for (see
    // tile_measurement_id()'s doc comment for the "air_quality" sentinel
    // case), at most SENSECAP_MEASUREMENT_ID_MAX - 1 characters plus the
    // NUL.
    char measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
    // The tile's title label (icon glyph + measurement name), created
    // once in tile_create()/tile_create_air_quality() and never recreated
    // by tile_update()/tile_update_air_quality() (only the value label
    // below changes on refresh).
    lv_obj_t *label_title;
    // The tile's value label (the formatted reading, e.g. "72.3 °F" or
    // "AQI 42") — the only part tile_update()/tile_update_air_quality()
    // rewrite on each refresh.
    lv_obj_t *label_value;
} tile_data_t;

// Sentinel measurement_id for the Air Quality tile, which isn't a real
// SenseCAP measurement — mirrors DashboardView.swift's SelectedTile.airQuality
// carrying its own fixed "air_quality" identity for the same reason.
// Fixed string, never changes at runtime; must exactly match
// history_chart.c's own AIR_QUALITY_ID constant.
static const char *AIR_QUALITY_ID = "air_quality";

// LV_EVENT_DELETE handler for a tile's container — frees the tile_data_t
// this tile's user_data points to, so tile teardown (e.g.
// dashboard_tileview_update()'s lv_obj_clean() on every refresh) doesn't
// leak that allocation.
// e: the LVGL delete event; its user_data (set via the
// lv_obj_add_event_cb() call in tile_create()/tile_create_air_quality())
// is the tile_data_t* to free. Must not be NULL, and its user_data must
// actually be a tile_data_t* (always true for tiles created by this
// file's own constructors).
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void tile_delete_cb(lv_event_t *e)
{
    tile_data_t *data = (tile_data_t *)lv_event_get_user_data(e);
    lv_mem_free(data);
}

// No explicit size/position here — the caller (dashboard_tileview.c)
// places this as one cell of a 3x3 grid via lv_obj_set_grid_cell() with
// LV_GRID_ALIGN_STRETCH, which sizes it to fill that cell automatically.
// parent: the LVGL object this new container becomes a child of; must
// not be NULL.
// Returns: the newly-created container object (non-NULL barring LVGL's
// own out-of-memory failure).
static lv_obj_t *create_container(lv_obj_t *parent)
{
    lv_obj_t *card = lv_obj_create(parent);
    lv_obj_set_style_pad_all(card, 4, 0);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(card, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    return card;
}

// Applied to label_title so a full measurement name ("Barometric
// Pressure") wraps to two lines instead of overflowing a grid cell's
// ~150px width the way it could get away with on the old one-tile-per-
// screen layout's much larger cards.
// label: the lv_label_t (an lv_obj_t) to style; must not be NULL, and
// should already contain its final text (long-mode wrapping is computed
// against the label's current content/width).
// Returns: nothing (void).
static void style_title_label(lv_obj_t *label)
{
    lv_obj_set_width(label, lv_pct(100));
    lv_label_set_long_mode(label, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_align(label, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_font(label, &lv_font_montserrat_14, 0);
}

// Formats a reading value + unit into a compact display string.
// out: caller-owned buffer the formatted, NUL-terminated string is
// written into; must not be NULL, and must have room for at least
// out_size bytes.
// out_size: capacity of `out` in bytes, including room for the trailing
// NUL. Every call site in this file passes a 48-byte buffer, comfortably
// large enough for any real value/unit pair this app formats. A
// too-small out_size truncates the result via snprintf()'s own
// truncation behavior.
// value: the numeric value to format; any finite double.
// unit: NUL-terminated unit suffix to append after a space (e.g. "°C",
// or "" for a unitless measurement); must not be NULL.
// Returns: nothing (void) — the formatted string is written into `out`.
static void format_value_into(char *out, size_t out_size, double value, const char *unit)
{
    // Mirrors ReadingFormatter.formatValue's trailing-zero trimming: a
    // whole number renders with no decimal, otherwise two decimals max.
    if (value == (double)(long)value) {
        snprintf(out, out_size, "%ld %s", (long)value, unit);
    } else {
        char buf[32];
        snprintf(buf, sizeof(buf), "%.2f", value);
        size_t len = strlen(buf);
        while (len > 0 && buf[len - 1] == '0') buf[--len] = '\0';
        if (len > 0 && buf[len - 1] == '.') buf[--len] = '\0';
        snprintf(out, out_size, "%s %s", buf, unit);
    }
}

// See tile.h for this function's full argument/return-value contract.
lv_obj_t *tile_create(lv_obj_t *parent, const sensecap_reading_t *reading)
{
    lv_obj_t *card = create_container(parent);

    tile_data_t *data = lv_mem_alloc(sizeof(tile_data_t));
    memset(data, 0, sizeof(*data));
    strncpy(data->measurement_id, reading->measurement_id, sizeof(data->measurement_id) - 1);

    const char *symbol = measurement_lv_symbol(reading->measurement_id);
    data->label_title = lv_label_create(card);
    lv_label_set_text_fmt(data->label_title, "%s  %s", symbol, reading->label);
    style_title_label(data->label_title);

    data->label_value = lv_label_create(card);
    lv_obj_set_style_text_font(data->label_value, &lv_font_montserrat_24, 0);

    lv_obj_set_user_data(card, data);
    lv_obj_add_event_cb(card, tile_delete_cb, LV_EVENT_DELETE, data);

    tile_update(card, reading);
    return card;
}

// See tile.h for this function's full argument/return-value contract.
void tile_update(lv_obj_t *tile, const sensecap_reading_t *reading)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);

    // Converts into the user's currently-selected display unit for
    // Temperature/Pressure/Wind Speed (see format/unit_preferences.h);
    // every other measurement_id passes reading->value/unit through
    // unchanged.
    double display_value;
    const char *display_unit;
    unit_preferences_apply(reading->measurement_id, reading->value, reading->unit, &display_value, &display_unit);

    char text[48];
    format_value_into(text, sizeof(text), display_value, display_unit);
    lv_label_set_text(data->label_value, text);
}

// See tile.h for this function's full argument/return-value contract.
lv_obj_t *tile_create_air_quality(lv_obj_t *parent, const air_quality_reading_t *reading)
{
    lv_obj_t *card = create_container(parent);

    tile_data_t *data = lv_mem_alloc(sizeof(tile_data_t));
    memset(data, 0, sizeof(*data));
    strncpy(data->measurement_id, AIR_QUALITY_ID, sizeof(data->measurement_id) - 1);

    data->label_title = lv_label_create(card);
    lv_label_set_text(data->label_title, LV_SYMBOL_WARNING "  Air Quality");
    style_title_label(data->label_title);

    data->label_value = lv_label_create(card);
    lv_obj_set_style_text_font(data->label_value, &lv_font_montserrat_24, 0);

    lv_obj_set_user_data(card, data);
    lv_obj_add_event_cb(card, tile_delete_cb, LV_EVENT_DELETE, data);

    tile_update_air_quality(card, reading);
    return card;
}

// See tile.h for this function's full argument/return-value contract.
void tile_update_air_quality(lv_obj_t *tile, const air_quality_reading_t *reading)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    lv_label_set_text_fmt(data->label_value, "AQI %d", reading->aqi);
}

// See tile.h for this function's full argument/return-value contract.
const char *tile_measurement_id(lv_obj_t *tile)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    return data->measurement_id;
}
