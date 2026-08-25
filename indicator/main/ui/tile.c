#include "tile.h"

#include <stdio.h>
#include <string.h>
#include "../format/measurement.h"
#include "../format/unit_conversion.h"

// Per-tile state stashed in the container's user_data, freed on
// LV_EVENT_DELETE — dashboard_tileview.c reads measurement_id back out of
// this (via tile_measurement_id()) to know which reading a tap/history
// request is for.
typedef struct {
    char measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
    lv_obj_t *label_title;
    lv_obj_t *label_value;
} tile_data_t;

// Sentinel measurement_id for the Air Quality tile, which isn't a real
// SenseCAP measurement — mirrors DashboardView.swift's SelectedTile.airQuality
// carrying its own fixed "air_quality" identity for the same reason.
static const char *AIR_QUALITY_ID = "air_quality";

static void tile_delete_cb(lv_event_t *e)
{
    tile_data_t *data = (tile_data_t *)lv_event_get_user_data(e);
    lv_mem_free(data);
}

// No explicit size/position here — the caller (dashboard_tileview.c)
// places this as one cell of a 3x3 grid via lv_obj_set_grid_cell() with
// LV_GRID_ALIGN_STRETCH, which sizes it to fill that cell automatically.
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
static void style_title_label(lv_obj_t *label)
{
    lv_obj_set_width(label, lv_pct(100));
    lv_label_set_long_mode(label, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_align(label, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_font(label, &lv_font_montserrat_14, 0);
}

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

void tile_update(lv_obj_t *tile, const sensecap_reading_t *reading)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    char text[48];
    format_value_into(text, sizeof(text), reading->value, reading->unit);
    lv_label_set_text(data->label_value, text);
}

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

void tile_update_air_quality(lv_obj_t *tile, const air_quality_reading_t *reading)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    lv_label_set_text_fmt(data->label_value, "AQI %d", reading->aqi);
}

const char *tile_measurement_id(lv_obj_t *tile)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    return data->measurement_id;
}
