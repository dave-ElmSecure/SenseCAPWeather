#include "tile.h"

#include <stdio.h>
#include <string.h>
#include "../format/measurement.h"
#include "../format/unit_conversion.h"
#include "../format/unit_preferences.h"
#include "../format/rain_accumulation.h"
#include "../format/trend.h"
#include "../net/history_cache.h"
#include "../sensor/onboard_sensor_history.h"
#include "format/i18n.h"
#include "fonts/sensecap_fonts.h"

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
    // The tile's secondary lines under the value, one label with up to
    // three lines: the 24-hour low/high ("v36 ^50" with LVGL's down/up
    // glyphs, no unit — the value above already shows it, and a ~150px
    // grid cell has no room to repeat it twice more); for Temperature
    // and Barometric Pressure the 3-hour trend ("+1.2 hPa in 3h", see
    // format/trend.h); and for Temperature the feels-like temperature
    // (see has_feels_like). One label rather than three so the extra lines
    // add only their text height, not the card's flex row gap, and still
    // fit the 3x3 grid cell. Rewritten by tile_refresh_extremes(); empty
    // when there's nothing to show.
    lv_obj_t *label_extremes;
    // Whether feels_like_c holds a feels-like temperature to show (set by
    // tile_set_feels_like(); only ever true for the Temperature tile).
    bool has_feels_like;
    // The feels-like temperature, °C (format/feels_like.h); meaningful
    // only when has_feels_like.
    double feels_like_c;
} tile_data_t;

// Sentinel measurement_id for the Air Quality tile, which isn't a real
// SenseCAP measurement — mirrors DashboardView.swift's SelectedTile.airQuality
// carrying its own fixed "air_quality" identity for the same reason.
// Fixed string, never changes at runtime; must exactly match
// history_chart.c's own AIR_QUALITY_ID constant.
static const char *AIR_QUALITY_ID = "air_quality";

// Sentinel measurement_ids for the four onboard-sensor tiles (see
// onboard_sensor_kind_t in tile.h) — same "not a real SenseCAP
// measurement_id" role AIR_QUALITY_ID plays above, indexed by
// onboard_sensor_kind_t's own enum values. All four share the "indoor_"
// prefix (see tile.h's onboard_sensor_kind_t doc comment for why: to
// stay visually/programmatically distinct from a same-named SenseCAP
// cloud measurement, e.g. measurement_id "4100" is itself labeled "CO2"
// — see format/measurement.c's kKnownMeasurements). Longest entry here
// is "indoor_humidity" (15 characters + NUL); see
// net/sensecap_client.h's SENSECAP_MEASUREMENT_ID_MAX doc comment for
// why that constant is sized to comfortably fit these (and, while at
// it, AIR_QUALITY_ID itself — see that comment for a real truncation
// bug this project found and fixed there).
static const char *ONBOARD_SENSOR_IDS[] = {
    [ONBOARD_SENSOR_CO2] = "indoor_co2",
    [ONBOARD_SENSOR_TVOC] = "indoor_tvoc",
    [ONBOARD_SENSOR_TEMPERATURE] = "indoor_temp",
    [ONBOARD_SENSOR_HUMIDITY] = "indoor_humidity",
};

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
    lv_obj_set_style_text_font(label, &sensecap_latin_14, 0);
}

// Number of decimal places the rain tiles always show — see
// format_value_into()'s `decimals` argument, and the equivalent rule in
// every other platform's tile formatter (e.g.
// ios/SenseCAP_Weather/Formatting/UnitConversion.swift's
// ReadingFormatter.displayString). Fixed at 1; not user-configurable.
#define RAIN_DECIMAL_PLACES 1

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
// decimals: number of decimal places to always show, or -1 for this
// app's usual "whole numbers bare, otherwise up to two decimals with
// trailing zeros trimmed" treatment. Valid range: [-1, 9]. Only the rain
// tiles pass a fixed count (RAIN_DECIMAL_PLACES); every other caller
// passes -1.
// Returns: nothing (void) — the formatted string is written into `out`.
static void format_value_into(char *out, size_t out_size, double value, const char *unit, int decimals)
{
    if (decimals >= 0) {
        snprintf(out, out_size, "%.*f %s", decimals, value, unit);
        return;
    }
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

// Creates a tile's (initially empty) 24-hour low/high label under its
// value label — shared by every tile_create*() function.
// card: the tile's container; must not be NULL.
// data: the tile's data, whose label_extremes is set; must not be NULL.
// Returns: nothing (void).
static void create_extremes_label(lv_obj_t *card, tile_data_t *data)
{
    data->label_extremes = lv_label_create(card);
    lv_obj_set_width(data->label_extremes, lv_pct(100));
    lv_label_set_long_mode(data->label_extremes, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(data->label_extremes, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_font(data->label_extremes, &sensecap_latin_14, 0);
    lv_obj_set_style_text_opa(data->label_extremes, LV_OPA_70, 0);
    lv_label_set_text(data->label_extremes, "");
}

// Formats one low/high figure for label_extremes: converted into the
// user's display unit, formatted like the tile's own value (rain always
// one decimal, AQI a whole number, else trailing zeros trimmed), but
// with no unit suffix.
// out: caller-owned buffer for the NUL-terminated result; must not be
// NULL; out_size bytes.
// out_size: capacity of `out`; callers pass 24 bytes.
// measurement_id: the tile's id (real, "air_quality", or onboard
// sentinel); must not be NULL.
// raw_value: the value in the cached history's raw unit.
// fallback_unit: the raw unit, passed to unit_preferences_apply(); must
// not be NULL.
// Returns: nothing (void).
static void format_extreme_into(char *out, size_t out_size, const char *measurement_id, double raw_value,
                                const char *fallback_unit)
{
    double display_value;
    const char *display_unit;
    unit_preferences_apply(measurement_id, raw_value, fallback_unit, &display_value, &display_unit);
    bool is_rain = strcmp(measurement_id, RAIN_ACCUMULATION_MEASUREMENT_ID) == 0 ||
                   strcmp(measurement_id, "4113") == 0;
    int decimals = is_rain ? RAIN_DECIMAL_PLACES : (strcmp(measurement_id, AIR_QUALITY_ID) == 0 ? 0 : -1);
    format_value_into(out, out_size, display_value, "", decimals);
    // format_value_into() always appends " <unit>"; with an empty unit
    // that leaves one trailing space to trim.
    size_t len = strlen(out);
    if (len > 0 && out[len - 1] == ' ') out[len - 1] = '\0';
}

// Scratch buffer for one measurement's cached history while working out
// its trend in tile_refresh_extremes() — static rather than stack-local
// because of its ~4.8KB size; only ever used on lvgl_task (or under
// display_lvgl_lock()), like every other function in this file.
static sensecap_history_point_t s_trend_points[HISTORY_CACHE_MAX_POINTS];

// Appends one line to a tile's secondary-lines text, with a newline before
// every line but the first.
// text, text_size: the buffer being built and its capacity; must not be
// NULL.
// line: the NUL-terminated line to append; must not be NULL.
// Returns: nothing (void). A line that doesn't fit is truncated.
static void append_detail_line(char *text, size_t text_size, const char *line)
{
    size_t used = strlen(text);
    if (used + 1 < text_size) {
        snprintf(text + used, text_size - used, "%s%s", used > 0 ? "\n" : "", line);
    }
}

// See tile.h for this function's full argument/return-value contract.
void tile_refresh_extremes(lv_obj_t *tile)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    if (data == NULL || data->label_extremes == NULL) {
        return;
    }
    const char *id = data->measurement_id;
    const char *fallback_unit = measurement_info_for(id)->unit;
    char text[128];
    text[0] = '\0';
    char line[48];

    // 24-hour low/high. Wind Direction is a compass bearing: a numeric
    // min/max of it (e.g. 3 and 358 for a steady northerly) is meaningless.
    double low = 0;
    double high = 0;
    if (strcmp(id, "4104") != 0 &&
        (onboard_sensor_history_get_range(id, &low, &high) || history_cache_get_range(id, &low, &high))) {
        char low_text[24];
        char high_text[24];
        format_extreme_into(low_text, sizeof(low_text), id, low, fallback_unit);
        format_extreme_into(high_text, sizeof(high_text), id, high, fallback_unit);
        snprintf(line, sizeof(line), LV_SYMBOL_DOWN "%s  " LV_SYMBOL_UP "%s", low_text, high_text);
        append_detail_line(text, sizeof(text), line);
    }

    // 3-hour trend (Temperature / Barometric Pressure only).
    size_t point_count = 0;
    double from = 0;
    double to = 0;
    if (trend_applies(id) && history_cache_get(id, s_trend_points, HISTORY_CACHE_MAX_POINTS, &point_count) &&
        trend_compute(s_trend_points, point_count, &from, &to)) {
        trend_format(line, sizeof(line), id, from, to, fallback_unit);
        append_detail_line(text, sizeof(text), line);
    }

    // Feels-like (Temperature only, when wind chill/heat index applies).
    if (data->has_feels_like) {
        double display_value;
        const char *display_unit;
        unit_preferences_apply("4097", data->feels_like_c, "\xC2\xB0" "C", &display_value, &display_unit);
        char value_text[24];
        format_value_into(value_text, sizeof(value_text), display_value, display_unit, -1);
        snprintf(line, sizeof(line), tr("Feels like %s"), value_text);
        append_detail_line(text, sizeof(text), line);
    }

    lv_label_set_text(data->label_extremes, text);
}

// See tile.h for this function's full argument/return-value contract.
void tile_set_feels_like(lv_obj_t *tile, bool has_feels_like, double feels_like_c)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    if (data == NULL) {
        return;
    }
    data->has_feels_like = has_feels_like;
    data->feels_like_c = feels_like_c;
    tile_refresh_extremes(tile);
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
    lv_label_set_text_fmt(data->label_title, "%s  %s", symbol, tr(reading->label));
    style_title_label(data->label_title);

    data->label_value = lv_label_create(card);
    lv_obj_set_style_text_font(data->label_value, &sensecap_latin_24, 0);
    create_extremes_label(card, data);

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

    // A rain figure is a sum of tipping-bucket increments (0.254 mm
    // apiece), so the trimming treatment below renders it as a long tail
    // of digits that reads as precision the measurement doesn't have —
    // these two always show exactly one decimal place instead.
    bool is_rain = strcmp(reading->measurement_id, RAIN_ACCUMULATION_MEASUREMENT_ID) == 0 ||
                   strcmp(reading->measurement_id, "4113") == 0;

    char text[48];
    format_value_into(text, sizeof(text), display_value, display_unit, is_rain ? RAIN_DECIMAL_PLACES : -1);
    lv_label_set_text(data->label_value, text);
    tile_refresh_extremes(tile);
}

// See tile.h for this function's full argument/return-value contract.
lv_obj_t *tile_create_air_quality(lv_obj_t *parent, const air_quality_reading_t *reading)
{
    lv_obj_t *card = create_container(parent);

    tile_data_t *data = lv_mem_alloc(sizeof(tile_data_t));
    memset(data, 0, sizeof(*data));
    strncpy(data->measurement_id, AIR_QUALITY_ID, sizeof(data->measurement_id) - 1);

    data->label_title = lv_label_create(card);
    lv_label_set_text(data->label_title, tile_air_quality_title());
    style_title_label(data->label_title);

    data->label_value = lv_label_create(card);
    lv_obj_set_style_text_font(data->label_value, &sensecap_latin_24, 0);
    create_extremes_label(card, data);

    lv_obj_set_user_data(card, data);
    lv_obj_add_event_cb(card, tile_delete_cb, LV_EVENT_DELETE, data);

    tile_update_air_quality(card, reading);
    return card;
}

// See tile.h for this function's full argument/return-value contract.
void tile_update_air_quality(lv_obj_t *tile, const air_quality_reading_t *reading)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    lv_label_set_text_fmt(data->label_value, tr("AQI %d"), reading->aqi);
    tile_refresh_extremes(tile);
}

// See tile.h for this function's full argument/return-value contract.
const char *tile_onboard_sensor_title(onboard_sensor_kind_t kind)
{
    // One title buffer per kind, so a caller holding one kind's title
    // isn't overwritten by a call for another. 64 bytes fits the symbol
    // plus the longest translated label ("Température intérieure").
    static char titles[4][64];
    const char *symbol;
    const char *label;
    int slot;
    switch (kind) {
    case ONBOARD_SENSOR_CO2: symbol = LV_SYMBOL_WARNING; label = "Indoor CO2"; slot = 0; break;
    case ONBOARD_SENSOR_TVOC: symbol = LV_SYMBOL_WARNING; label = "Indoor TVOC"; slot = 1; break;
    case ONBOARD_SENSOR_TEMPERATURE: // no built-in thermometer glyph, see measurement.c's identical choice
        symbol = LV_SYMBOL_CHARGE; label = "Indoor Temperature"; slot = 2; break;
    case ONBOARD_SENSOR_HUMIDITY:
    default: symbol = LV_SYMBOL_TINT; label = "Indoor Humidity"; slot = 3; break;
    }
    snprintf(titles[slot], sizeof(titles[slot]), "%s  %s", symbol, tr(label));
    return titles[slot];
}

// See tile.h for this function's full argument/return-value contract.
const char *tile_air_quality_title(void)
{
    static char title[64]; // the symbol plus the translated "Air Quality"
    snprintf(title, sizeof(title), LV_SYMBOL_WARNING "  %s", tr("Air Quality"));
    return title;
}

// Formats one onboard-sensor reading into `data->label_value`'s text —
// shared by tile_create_onboard_sensor() (via tile_update_onboard_sensor())
// and tile_update_onboard_sensor() itself, so both constructor and
// updater format identically.
// data: the tile's own per-tile state; must not be NULL, and its
// label_value must already exist (both callers create it before calling
// this).
// kind: which onboard reading `value`/`valid` are for.
// value: see tile_create_onboard_sensor()'s `value` — same contract.
// valid: see tile_create_onboard_sensor()'s `valid` — same contract.
// Returns: nothing (void).
static void set_onboard_sensor_value_text(tile_data_t *data, onboard_sensor_kind_t kind, float value, bool valid)
{
    if (!valid) {
        // No packet of this type received since boot yet (see
        // onboard_sensor_data_t's per-field `_valid` doc comments) —
        // an em dash placeholder rather than a misleading "0" reading.
        lv_label_set_text(data->label_value, "\xE2\x80\x94" /* — */);
        return;
    }

    char text[48];
    switch (kind) {
    case ONBOARD_SENSOR_CO2:
        format_value_into(text, sizeof(text), value, "ppm", -1);
        break;
    case ONBOARD_SENSOR_TVOC:
        // Unitless index (see onboard_sensor_data_t.tvoc_index's doc
        // comment) — same empty-unit convention format_value_into()
        // already uses for e.g. UV Index tiles (see
        // format/measurement.c's "4190" entry).
        format_value_into(text, sizeof(text), value, "", -1);
        break;
    case ONBOARD_SENSOR_TEMPERATURE: {
        // Routed through the same Fahrenheit/Celsius display preference
        // as the outdoor Temperature tile (measurement_id "4097")
        // — see format/unit_preferences.c's "indoor_temp" case, added
        // alongside "4097" specifically so this tile respects the
        // user's Settings choice too, rather than always showing raw
        // Celsius regardless of what Settings says everywhere else.
        double display_value;
        const char *display_unit;
        unit_preferences_apply(ONBOARD_SENSOR_IDS[ONBOARD_SENSOR_TEMPERATURE], value, "\xC2\xB0" "C", &display_value,
                                &display_unit);
        format_value_into(text, sizeof(text), display_value, display_unit, -1);
        break;
    }
    case ONBOARD_SENSOR_HUMIDITY:
    default:
        format_value_into(text, sizeof(text), value, "%RH", -1);
        break;
    }
    lv_label_set_text(data->label_value, text);
}

// See tile.h for this function's full argument/return-value contract.
lv_obj_t *tile_create_onboard_sensor(lv_obj_t *parent, onboard_sensor_kind_t kind, float value, bool valid)
{
    lv_obj_t *card = create_container(parent);

    tile_data_t *data = lv_mem_alloc(sizeof(tile_data_t));
    memset(data, 0, sizeof(*data));
    strncpy(data->measurement_id, ONBOARD_SENSOR_IDS[kind], sizeof(data->measurement_id) - 1);

    data->label_title = lv_label_create(card);
    lv_label_set_text(data->label_title, tile_onboard_sensor_title(kind));
    style_title_label(data->label_title);

    data->label_value = lv_label_create(card);
    lv_obj_set_style_text_font(data->label_value, &sensecap_latin_24, 0);
    create_extremes_label(card, data);

    lv_obj_set_user_data(card, data);
    lv_obj_add_event_cb(card, tile_delete_cb, LV_EVENT_DELETE, data);

    tile_update_onboard_sensor(card, kind, value, valid);
    return card;
}

// See tile.h for this function's full argument/return-value contract.
void tile_update_onboard_sensor(lv_obj_t *tile, onboard_sensor_kind_t kind, float value, bool valid)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    set_onboard_sensor_value_text(data, kind, value, valid);
    tile_refresh_extremes(tile);
}

// See tile.h for this function's full argument/return-value contract.
const char *tile_title(lv_obj_t *tile)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    return lv_label_get_text(data->label_title);
}

// See tile.h for this function's full argument/return-value contract.
const char *tile_onboard_sensor_id(onboard_sensor_kind_t kind)
{
    return ONBOARD_SENSOR_IDS[kind];
}

// See tile.h for this function's full argument/return-value contract.
const char *tile_measurement_id(lv_obj_t *tile)
{
    tile_data_t *data = (tile_data_t *)lv_obj_get_user_data(tile);
    return data->measurement_id;
}
