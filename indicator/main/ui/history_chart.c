#include "history_chart.h"

#include <string.h>
#include "lvgl.h"
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "../net/sensecap_client.h"
#include "../net/history_cache.h"
#include "../sensor/onboard_sensor_history.h"
#include "../format/measurement.h"
#include "../format/rain_accumulation.h"
#include "../format/unit_preferences.h"
#include "format/i18n.h"
#include "fonts/sensecap_fonts.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "history_chart";
// Sentinel measurement_id string identifying the Air Quality tile/chart,
// which isn't a real SenseCAP measurement_id — must exactly match
// tile.c's own AIR_QUALITY_ID constant. Fixed string, never changes at
// runtime.
static const char *AIR_QUALITY_ID = "air_quality"; // matches tile.c's sentinel

// Plain-text title + Y-axis fallback unit for one of ui/tile.c's four
// onboard-sensor sentinel measurement_ids — this file's own duplicate of
// that information (matches this file's existing AIR_QUALITY_ID
// duplication, and measurement_info_for()'s role for real SenseCAP
// ids), since this file needs both a title (history_chart_show()) and a
// unit (apply_points_to_chart()) for a onboard-sensor chart, and
// measurement_info_for() only knows about real SenseCAP measurement_ids
// (an onboard sentinel id falls through to its generic "Measurement
// <id>"/"" fallback, which is wrong for these).
typedef struct {
    const char *label;
    const char *unit;
} onboard_chart_info_t;

// Looks up onboard_chart_info_t for one of ui/tile.c's four onboard
// sentinel ids. The "indoor_temp" unit here ("\xC2\xB0""C") is only ever
// used as unit_preferences_apply()'s fallback_unit argument, which that
// function ignores for "indoor_temp" (it always substitutes the user's
// selected Fahrenheit/Celsius symbol instead — see
// format/unit_preferences.c) — included anyway for a sensible value if
// that ever changes.
// measurement_id: the id to look up; must not be NULL. Any string not
// matching one of the four onboard sentinels is not an error here — see
// this function's own bool return.
// out: the matched info, only meaningful when this function returns
// true; must not be NULL.
// Returns: true if measurement_id matched one of the four onboard
// sentinels (in which case *out is filled in); false otherwise (in
// which case *out is left untouched).
static bool onboard_chart_info_for(const char *measurement_id, onboard_chart_info_t *out)
{
    if (strcmp(measurement_id, "indoor_co2") == 0) {
        *out = (onboard_chart_info_t){"Indoor CO2", "ppm"};
        return true;
    }
    if (strcmp(measurement_id, "indoor_tvoc") == 0) {
        *out = (onboard_chart_info_t){"Indoor TVOC", ""};
        return true;
    }
    if (strcmp(measurement_id, "indoor_temp") == 0) {
        *out = (onboard_chart_info_t){"Indoor Temperature", "\xC2\xB0" "C"};
        return true;
    }
    if (strcmp(measurement_id, "indoor_humidity") == 0) {
        *out = (onboard_chart_info_t){"Indoor Humidity", "%RH"};
        return true;
    }
    return false;
}

// Maximum number of history points this screen plots at once. Meaning/
// range: a full 24 hours at a 5-minute cadence (~300 points) — more
// points than the ~400px plot has pixels un-zoomed, but each still gets
// several pixels at the zoom levels (see MAX_ZOOM_LEVEL), and well within
// what an lv_chart can plot. Fixed at the larger of
// net/history_cache.h's HISTORY_CACHE_MAX_POINTS (SenseCAP/Air Quality,
// 300 — see its doc comment for why it's no longer 96) and
// sensor/onboard_sensor_history.h's ONBOARD_HISTORY_MAX_POINTS (this
// app's own 5-minute local sampling, 288) — so this screen never asks
// either source for more points than it's willing to plot, and never
// plots fewer than either source could supply; not user-configurable.
#define MAX_CHART_POINTS \
    (HISTORY_CACHE_MAX_POINTS > ONBOARD_HISTORY_MAX_POINTS ? HISTORY_CACHE_MAX_POINTS : ONBOARD_HISTORY_MAX_POINTS)

// Number of Y-axis scale labels shown in the column to the left of the
// chart — evenly spaced from the topmost (highest-value) label to the
// bottommost (lowest-value) one, inclusive, matching how
// LV_FLEX_ALIGN_SPACE_BETWEEN spaces them vertically (see
// history_chart_show()). Fixed at 5 (highest, two intermediate values,
// lowest); not user-configurable. Must match the size of the
// s_axis_labels array below.
#define AXIS_LABEL_COUNT 5

// Width, in pixels, of the column reserved for Y-axis scale labels to
// the left of the chart. Meaning/range: wide enough for a typical
// "1234.5 unit"-shaped label at Montserrat 14pt without wrapping or
// overflowing, on this device's 480px-wide screen; not
// user-configurable.
#define AXIS_COL_WIDTH 68

// Highest zoom level the "+" button reaches. Zoom level n shows 1/2^n of
// the 24 hours (lv_chart_set_zoom_x factor 256 << n, where 256 = 1x), so
// level 5 = 32x = 45 minutes on screen — the closest power of two to the
// other platforms' 30-minute minimum zoom window. Range [0, 5]: level 5's
// content width (~400px * 32 ≈ 12,800px) stays well inside lv_coord_t's
// 16-bit range; not user-configurable.
#define MAX_ZOOM_LEVEL 5

// The currently-shown full-screen chart object, or NULL when no chart
// screen is currently displayed/being built. Created in
// history_chart_show(), deleted (asynchronously) in back_btn_cb().
static lv_obj_t *s_screen = NULL;
// The screen that was active before history_chart_show() was called
// (the dashboard tileview) — back_btn_cb() reloads this on Back. NULL
// only if history_chart_show() was somehow called with no screen active,
// which doesn't happen in this app's normal flow.
static lv_obj_t *s_previous_screen = NULL;
// The lv_chart widget on the current chart screen, or NULL when no chart
// screen exists. apply_points_to_chart() writes cached points into this.
static lv_obj_t *s_chart = NULL;
// The single data series plotted on s_chart, or NULL when no chart
// screen exists.
static lv_chart_series_t *s_series = NULL;
// The header label showing the current chart's title (a measurement
// label, or "Air Quality"), or NULL when no chart screen exists.
static lv_obj_t *s_title_label = NULL;
// The Y-axis scale labels shown to the left of the chart, top to bottom
// — s_axis_labels[0] is the topmost label (the highest plotted value),
// s_axis_labels[AXIS_LABEL_COUNT - 1] is the bottommost (the lowest).
// Created once (empty) in history_chart_show(); their text is
// (re)computed by apply_points_to_chart() right after, and left empty if
// there's no cached data yet to show a scale for. All NULL when no chart
// screen exists.
static lv_obj_t *s_axis_labels[AXIS_LABEL_COUNT];
// Formats one Y-axis scale label from a raw data value plus an optional
// unit suffix. Same trailing-zero-trimming idea as tile.c's own
// format_value_into() (duplicated rather than shared — matches this
// repo's no-shared-code-between-files convention noted elsewhere in this
// app), but always rounds to at most 1 decimal place (not tile.c's 2), to
// keep the label narrow enough for AXIS_COL_WIDTH's fixed pixel budget.
// out: caller-owned buffer the formatted, NUL-terminated string is
// written into; must not be NULL, and must have room for at least
// out_size bytes.
// out_size: capacity of `out` in bytes, including room for the trailing
// NUL. Every call site in this file passes a 16-byte buffer, comfortably
// large enough for any real value/unit pair this screen plots.
// value: the axis value to format; any finite double.
// unit: NUL-terminated unit suffix to append after a space (e.g. "°C"),
// or "" to omit the suffix entirely (used for the unitless Air Quality
// axis, matching tile.c's plain "AQI %d" display). Must not be NULL.
// Returns: nothing (void).
static void format_axis_label(char *out, size_t out_size, double value, const char *unit)
{
    char buf[16];
    snprintf(buf, sizeof(buf), "%.1f", value);
    size_t len = strlen(buf);
    while (len > 0 && buf[len - 1] == '0') buf[--len] = '\0';
    if (len > 0 && buf[len - 1] == '.') buf[--len] = '\0';
    if (unit[0] != '\0') {
        snprintf(out, out_size, "%s %s", buf, unit);
    } else {
        snprintf(out, out_size, "%s", buf);
    }
}

// The "Min … / Max …" summary label between the header and the chart,
// showing the true lowest/highest value in the part of the 24 hours
// currently on screen (all of it un-zoomed, see update_extremes_label()),
// in the user's display unit — mirrors HistoryChartView.swift's
// extremesRow. Created (empty) in history_chart_show(); filled in by
// apply_points_to_chart(), left empty if there's no cached data yet.
// NULL when no chart screen exists.
static lv_obj_t *s_extremes_label = NULL;
// Current zoom level, [0, MAX_ZOOM_LEVEL]: 0 = the whole 24 hours fits
// on screen (no scrolling), each step up doubles the horizontal zoom
// (see MAX_ZOOM_LEVEL). Reset to 0 every time a chart opens.
static int s_zoom_level = 0;
// The "-" (zoom out) and "+" (zoom in) header buttons, disabled at their
// limits by update_zoom_buttons(). NULL when no chart screen exists.
static lv_obj_t *s_zoom_out_btn = NULL;
static lv_obj_t *s_zoom_in_btn = NULL;
// The points currently plotted (raw unit, ascending by time) and how
// many — kept so the min/max label can be recomputed for whatever part
// of the chart is scrolled into view, without re-reading the cache.
// s_points points at history_chart_show()'s static buffer; s_point_count
// is in [0, MAX_CHART_POINTS], 0 when nothing is cached.
static const sensecap_history_point_t *s_points = NULL;
static size_t s_point_count = 0;
// Rain Accumulation ("4213") only: the running rain cumulative (mm)
// behind each of s_points' trailing 24-hour totals, parallel to s_points
// (entry i belongs to s_points[i]) — see net/history_cache.h's
// history_cache_get_rain(). Lets update_extremes_label() add a "Total"
// for exactly the stretch on screen: s_rain_cumulative[last] -
// s_rain_cumulative[first]. Points at history_chart_show()'s
// lazily-allocated PSRAM buffer; NULL for every other chart, or when no
// cumulative is available (the "Total" is then simply left off).
static const double *s_rain_cumulative = NULL;
// The id the current chart is for (copied, NUL-terminated, at most
// SENSECAP_MEASUREMENT_ID_MAX - 1 chars) and its raw-unit fallback suffix
// (a pointer to a string literal, never NULL) — what format_extreme()
// needs to label the min/max correctly on every scroll.
static char s_measurement_id[SENSECAP_MEASUREMENT_ID_MAX];
static const char *s_fallback_unit = "";

// Formats one min/max figure for s_extremes_label: the raw value is
// converted into the user's display unit via unit_preferences_apply(),
// then formatted the same way as the Y-axis labels (format_axis_label(),
// at most one decimal, trailing zeros trimmed) — except that the two
// rain measurements ("4113" Rainfall (hourly), "4213" Rain (Last 24h))
// always show exactly one decimal place, matching their dashboard tiles.
// out: caller-owned buffer for the NUL-terminated result; must not be
// NULL and must hold at least out_size bytes.
// out_size: capacity of `out` in bytes, including the trailing NUL; the
// one call site passes 24 bytes, ample for any value/unit pair here.
// raw_value: the value in SenseCAP's/Open-Meteo's/the onboard sensor's
// own raw unit; any finite double.
// measurement_id: NUL-terminated id the value belongs to (see
// apply_points_to_chart()); must not be NULL.
// fallback_unit: NUL-terminated raw unit suffix ("" for none); must not
// be NULL.
// Returns: nothing (void).
static void format_extreme(char *out, size_t out_size, double raw_value, const char *measurement_id,
                           const char *fallback_unit)
{
    double display_value;
    const char *display_unit;
    unit_preferences_apply(measurement_id, raw_value, fallback_unit, &display_value, &display_unit);
    bool is_rain = strcmp(measurement_id, "4113") == 0 ||
                   strcmp(measurement_id, RAIN_ACCUMULATION_MEASUREMENT_ID) == 0;
    if (!is_rain) {
        format_axis_label(out, out_size, display_value, display_unit);
    } else if (display_unit[0] != '\0') {
        snprintf(out, out_size, "%.1f %s", display_value, display_unit);
    } else {
        snprintf(out, out_size, "%.1f", display_value);
    }
}

// Recomputes s_extremes_label from the points currently scrolled into
// view: the whole 24 hours at zoom level 0, or just the visible stretch
// when zoomed in — so the min/max follow the zoom/scroll, matching the
// other platforms. A line chart draws point i at x = i * (W - 1) /
// (count - 1) across its zoomed content width W (lv_chart's own
// layout), so the visible index range follows from the scroll offset.
// Uses s_points/s_point_count/s_measurement_id/s_fallback_unit; leaves
// the label empty when nothing is cached, and shows dashes if no point
// happens to fall in view. For Rain Accumulation (when s_rain_cumulative
// is set) it also appends "Total": the rain that fell between the first
// and last points in view, so that figure follows the zoom/scroll too.
// Called after every plot, scroll, and zoom.
// Takes no arguments. Returns: nothing (void).
static void update_extremes_label(void)
{
    if (s_extremes_label == NULL || s_chart == NULL) {
        return;
    }
    if (s_point_count == 0) {
        lv_label_set_text(s_extremes_label, "");
        return;
    }
    size_t first = 0;
    size_t last = s_point_count - 1;
    if (s_zoom_level > 0 && s_point_count > 1) {
        int32_t view_w = lv_obj_get_content_width(s_chart);
        int32_t total_w = (view_w * (int32_t)lv_chart_get_zoom_x(s_chart)) >> 8;
        int32_t scroll_x = lv_obj_get_scroll_x(s_chart);
        if (total_w > 1) {
            double per_point = (double)(total_w - 1) / (double)(s_point_count - 1); // px between neighbours
            double lo = (double)scroll_x / per_point;
            double hi = (double)(scroll_x + view_w) / per_point;
            if (lo < 0) lo = 0;
            if (hi > (double)(s_point_count - 1)) hi = (double)(s_point_count - 1);
            first = (size_t)(lo + 0.999); // first index at or right of the left edge
            last = (size_t)hi;            // last index at or left of the right edge
        }
    }
    if (first > last) {
        if (s_rain_cumulative != NULL) {
            lv_label_set_text_fmt(s_extremes_label, LV_SYMBOL_DOWN " %s --   " LV_SYMBOL_UP " %s --   %s --", tr("Min"),
                                  tr("Max"), tr("Total"));
        } else {
            lv_label_set_text_fmt(s_extremes_label, LV_SYMBOL_DOWN " %s --      " LV_SYMBOL_UP " %s --", tr("Min"),
                                  tr("Max"));
        }
        return;
    }
    double min_value = s_points[first].value;
    double max_value = s_points[first].value;
    for (size_t i = first + 1; i <= last; i++) {
        if (s_points[i].value < min_value) min_value = s_points[i].value;
        if (s_points[i].value > max_value) max_value = s_points[i].value;
    }
    char min_text[24];
    char max_text[24];
    format_extreme(min_text, sizeof(min_text), min_value, s_measurement_id, s_fallback_unit);
    format_extreme(max_text, sizeof(max_text), max_value, s_measurement_id, s_fallback_unit);
    if (s_rain_cumulative != NULL) {
        // Narrower gaps than the plain Min/Max line, so all three figures
        // fit on one line of this 480px-wide screen.
        double total = s_rain_cumulative[last] - s_rain_cumulative[first];
        char total_text[24];
        format_extreme(total_text, sizeof(total_text), total > 0.0 ? total : 0.0, s_measurement_id,
                       s_fallback_unit);
        lv_label_set_text_fmt(s_extremes_label, LV_SYMBOL_DOWN " %s %s   " LV_SYMBOL_UP " %s %s   %s %s", tr("Min"),
                              min_text, tr("Max"), max_text, tr("Total"), total_text);
        return;
    }
    lv_label_set_text_fmt(s_extremes_label, LV_SYMBOL_DOWN " %s %s      " LV_SYMBOL_UP " %s %s", tr("Min"), min_text,
                          tr("Max"), max_text);
}

// Enables/disables the zoom buttons for s_zoom_level: "-" only while
// zoomed in, "+" only below MAX_ZOOM_LEVEL. Takes no arguments.
// Returns: nothing (void).
static void update_zoom_buttons(void)
{
    if (s_zoom_level > 0) {
        lv_obj_clear_state(s_zoom_out_btn, LV_STATE_DISABLED);
    } else {
        lv_obj_add_state(s_zoom_out_btn, LV_STATE_DISABLED);
    }
    if (s_zoom_level < MAX_ZOOM_LEVEL) {
        lv_obj_clear_state(s_zoom_in_btn, LV_STATE_DISABLED);
    } else {
        lv_obj_add_state(s_zoom_in_btn, LV_STATE_DISABLED);
    }
}

// Changes the zoom level by `delta`, keeping the middle of the current
// view in the middle, then refreshes the buttons and min/max label.
// Zooming in makes the chart wider than the screen, and lv_chart then
// scrolls horizontally by touch drag on its own — no extra pan code.
// delta: +1 (zoom in) or -1 (zoom out); the result is clamped to
// [0, MAX_ZOOM_LEVEL], so a press at a limit does nothing.
// Returns: nothing (void).
static void change_zoom(int delta)
{
    int level = s_zoom_level + delta;
    if (level < 0) level = 0;
    if (level > MAX_ZOOM_LEVEL) level = MAX_ZOOM_LEVEL;
    if (level == s_zoom_level) {
        return;
    }
    int32_t view_w = lv_obj_get_content_width(s_chart);
    int32_t old_total = (view_w * (int32_t)lv_chart_get_zoom_x(s_chart)) >> 8;
    // Fraction of the content (0..1) at the centre of the current view.
    double centre = old_total > 0 ? (lv_obj_get_scroll_x(s_chart) + view_w / 2.0) / (double)old_total : 0.5;

    s_zoom_level = level;
    lv_chart_set_zoom_x(s_chart, (uint16_t)(LV_IMG_ZOOM_NONE << level));
    lv_obj_update_layout(s_chart);

    int32_t new_total = (view_w * (int32_t)lv_chart_get_zoom_x(s_chart)) >> 8;
    int32_t target = (int32_t)(centre * new_total - view_w / 2.0);
    if (target < 0) target = 0;
    if (target > new_total - view_w) target = new_total - view_w > 0 ? new_total - view_w : 0;
    lv_obj_scroll_to_x(s_chart, target, LV_ANIM_OFF);

    update_zoom_buttons();
    update_extremes_label();
}

// LV_EVENT_CLICKED handler for the "+" header button. e: unused.
// Returns: nothing (void).
static void zoom_in_btn_cb(lv_event_t *e)
{
    (void)e;
    change_zoom(+1);
}

// LV_EVENT_CLICKED handler for the "-" header button. e: unused.
// Returns: nothing (void).
static void zoom_out_btn_cb(lv_event_t *e)
{
    (void)e;
    change_zoom(-1);
}

// LV_EVENT_SCROLL handler on s_chart — keeps the min/max label in step
// with whatever stretch the user has dragged into view. e: unused.
// Returns: nothing (void).
static void chart_scroll_cb(lv_event_t *e)
{
    (void)e;
    update_extremes_label();
}

// Plots `points`/`count` (already read from net/history_cache.h or
// sensor/onboard_sensor_history.h by the caller, depending on
// measurement_id — see history_chart_show()) onto s_chart and
// (re)computes the Y-axis scale labels — the only place this file ever
// touches s_chart/s_series/s_axis_labels. Runs synchronously on
// whatever task calls it (always the LVGL task — see
// history_chart_show()'s doc comment); unlike this app's earlier
// per-tap-fetch design, there is no task boundary here anymore, since
// the data that produced this — a network fetch for a real SenseCAP/Air
// Quality reading, or a local sample for an onboard-sensor reading —
// already happened separately, in the background (net/history_cache.h's
// history_cache_refresh() or sensor/onboard_sensor_history.h's
// onboard_sensor_history_sample(), both called from app_main.c's
// refresh_timer_cb()/refresh_task()).
//
// Raw SenseCAP/Open-Meteo values span wildly different magnitudes
// depending on measurement — Barometric Pressure is in pascals (~100,000)
// and AQI runs 0-500, while LVGL's chart defaults to a 0-100 Y-range and
// `lv_coord_t` is a 16-bit type by default (max ~32767) — casting a raw
// pascal value straight into it doesn't just render off-scale, it
// overflows the storage itself. Rather than special-case every
// measurement's known unit range, every dataset here is normalized into
// a fixed 0-1000 display range based on its own min/max, which works for
// any measurement without per-type knowledge. The chart itself only ever
// plots this normalized 0-1000 range internally — s_axis_labels (see
// below) is what shows the real min/max span next to it, so the
// normalization stays invisible to the person looking at the screen.
//
// points: array of history points to plot, ascending by time; must not
// be NULL if count > 0.
// count: number of valid entries in `points`. Valid range: [0,
// MAX_CHART_POINTS]. 0 means there's nothing cached yet for this chart's
// measurement (see history_chart_show()) — not necessarily an error.
// measurement_id: NUL-terminated measurement_id string (or
// AIR_QUALITY_ID) `points` was fetched for — used to look up the right
// unit suffix for the Y-axis scale labels; must not be NULL.
// Returns: nothing (void).
static void apply_points_to_chart(const sensecap_history_point_t *points, size_t count, const char *measurement_id)
{
    lv_chart_set_point_count(s_chart, count > 0 ? count : 1);
    lv_chart_set_all_value(s_chart, s_series, LV_CHART_POINT_NONE);

    if (count > 0) {
        double min_value = points[0].value;
        double max_value = points[0].value;
        for (size_t i = 1; i < count; i++) {
            if (points[i].value < min_value) min_value = points[i].value;
            if (points[i].value > max_value) max_value = points[i].value;
        }
        // Rainfall is a quantity, not a level: "no rain" is a meaningful
        // zero, and a 24-hour rain total fitted to its own min/max would
        // make a dry-ish day's hundredths of a millimeter fill the chart
        // as though it were a downpour. Anchored at 0 instead, matching
        // the other platforms' rain charts.
        if (strcmp(measurement_id, RAIN_ACCUMULATION_MEASUREMENT_ID) == 0) {
            min_value = 0;
            if (max_value <= 0) {
                max_value = 1; // a bone-dry window still needs a non-degenerate range
            }
        }

        if (max_value <= min_value) {
            // All points equal (or only one point) — pad symmetrically so
            // the range below isn't degenerate (zero-width).
            min_value -= 1;
            max_value += 1;
        }

        const lv_coord_t display_min = 0;
        const lv_coord_t display_max = 1000;
        lv_chart_set_range(s_chart, LV_CHART_AXIS_PRIMARY_Y, display_min, display_max);

        for (size_t i = 0; i < count; i++) {
            double normalized = (points[i].value - min_value) / (max_value - min_value);
            lv_coord_t scaled = (lv_coord_t)(display_min + normalized * (display_max - display_min));
            lv_chart_set_next_value(s_chart, s_series, scaled);
        }

        // s_axis_labels[0] sits at the top of its flex column (the
        // highest value); the last entry sits at the bottom (the
        // lowest) — see history_chart_show()'s LV_FLEX_ALIGN_SPACE_BETWEEN
        // column layout, which spaces AXIS_LABEL_COUNT children evenly
        // from top to bottom to match this same linear min-to-max span.
        //
        // Each raw label value is converted into the user's
        // currently-selected display unit via unit_preferences_apply() —
        // safe to do per-label (rather than converting min_value/
        // max_value once up front) because every conversion it applies
        // is a linear scale and/or offset, so converting first and
        // interpolating after (or interpolating first and converting
        // after, as done here) produce the same result.
        // measurement_info_for(AIR_QUALITY_ID) hits its own generic
        // fallback case (unrecognized id) and returns unit == "", so the
        // Air Quality axis's fallback_unit comes out empty automatically
        // without needing to special-case it here. An onboard-sensor
        // sentinel id hits that same generic fallback too, but ppm/%RH
        // aren't correctly "" the way Air Quality's happens to be, so
        // those DO need onboard_chart_info_for()'s explicit lookup.
        onboard_chart_info_t onboard_info;
        const char *fallback_unit = onboard_chart_info_for(measurement_id, &onboard_info)
                                         ? onboard_info.unit
                                         : measurement_info_for(measurement_id)->unit;
        for (int i = 0; i < AXIS_LABEL_COUNT; i++) {
            double fraction = (double)i / (AXIS_LABEL_COUNT - 1); // 0.0 (top) .. 1.0 (bottom)
            double raw_label_value = max_value - fraction * (max_value - min_value);
            double display_value;
            const char *display_unit;
            unit_preferences_apply(measurement_id, raw_label_value, fallback_unit, &display_value, &display_unit);
            char label_text[16];
            format_axis_label(label_text, sizeof(label_text), display_value, display_unit);
            lv_label_set_text(s_axis_labels[i], label_text);
        }

        s_fallback_unit = fallback_unit;

        ESP_LOGI(TAG, "chart: %u point(s) plotted, raw value range [%.2f, %.2f]", (unsigned)count, min_value,
                 max_value);
    } else {
        // No cached data to show a scale for yet — clear any labels left
        // over from a previous, different chart rather than showing
        // stale numbers.
        for (int i = 0; i < AXIS_LABEL_COUNT; i++) {
            lv_label_set_text(s_axis_labels[i], "");
        }
        ESP_LOGI(TAG, "chart: no cached history yet for %s", measurement_id);
    }

    s_points = points;
    s_point_count = count;
    lv_chart_refresh(s_chart);
    update_extremes_label();
}

// LV_EVENT_CLICKED handler for the chart screen's "Back" button — returns
// to the dashboard and deletes the chart screen.
// e: the LVGL click event; unused (this handler doesn't need any details
// from it beyond the fact that a click happened).
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void back_btn_cb(lv_event_t *e)
{
    (void)e;
    if (s_previous_screen != NULL) {
        lv_scr_load(s_previous_screen);
    }
    lv_obj_t *to_delete = s_screen;
    s_screen = NULL;
    // The widgets below are deleted with the screen; drop the pointers so
    // nothing touches them afterwards.
    s_chart = NULL;
    s_extremes_label = NULL;
    s_zoom_in_btn = NULL;
    s_zoom_out_btn = NULL;
    lv_obj_del_async(to_delete); // deferred: the screen we're deleting may still be mid-event-dispatch
}

// See history_chart.h for this function's full argument contract and
// behavior overview.
void history_chart_show(const char *measurement_id)
{
    s_previous_screen = lv_scr_act();

    s_screen = lv_obj_create(NULL);
    lv_obj_set_flex_flow(s_screen, LV_FLEX_FLOW_COLUMN);

    lv_obj_t *header = lv_obj_create(s_screen);
    lv_obj_set_size(header, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(header, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(header, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);

    lv_obj_t *back_btn = lv_btn_create(header);
    lv_obj_add_event_cb(back_btn, back_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_label_set_text_fmt(lv_label_create(back_btn), LV_SYMBOL_LEFT " %s", tr("Back"));

    bool is_air_quality = strcmp(measurement_id, AIR_QUALITY_ID) == 0;
    onboard_chart_info_t onboard_info;
    bool is_onboard = onboard_chart_info_for(measurement_id, &onboard_info);
    s_title_label = lv_label_create(header);
    const char *title = is_air_quality ? "Air Quality"
                         : is_onboard  ? onboard_info.label
                                       : measurement_info_for(measurement_id)->label;
    lv_label_set_text(s_title_label, tr(title));

    // Zoom out / zoom in buttons, right side of the header — see
    // change_zoom(). Every chart opens un-zoomed.
    s_zoom_level = 0;
    lv_obj_t *zoom_box = lv_obj_create(header);
    lv_obj_set_size(zoom_box, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    lv_obj_set_style_pad_all(zoom_box, 0, 0);
    lv_obj_set_style_pad_column(zoom_box, 8, 0);
    lv_obj_set_style_border_width(zoom_box, 0, 0);
    lv_obj_set_style_bg_opa(zoom_box, LV_OPA_TRANSP, 0);
    lv_obj_set_flex_flow(zoom_box, LV_FLEX_FLOW_ROW);
    s_zoom_out_btn = lv_btn_create(zoom_box);
    lv_obj_add_event_cb(s_zoom_out_btn, zoom_out_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_label_set_text(lv_label_create(s_zoom_out_btn), LV_SYMBOL_MINUS);
    s_zoom_in_btn = lv_btn_create(zoom_box);
    lv_obj_add_event_cb(s_zoom_in_btn, zoom_in_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_label_set_text(lv_label_create(s_zoom_in_btn), LV_SYMBOL_PLUS);

    strncpy(s_measurement_id, measurement_id, sizeof(s_measurement_id) - 1);
    s_measurement_id[sizeof(s_measurement_id) - 1] = '\0';
    s_fallback_unit = "";
    s_points = NULL;
    s_point_count = 0;
    s_rain_cumulative = NULL;

    // Min/max summary for the 24 hours shown — see s_extremes_label.
    // Starts empty; apply_points_to_chart() below fills it in.
    s_extremes_label = lv_label_create(s_screen);
    lv_label_set_text(s_extremes_label, "");

    // Row holding the Y-axis scale column on the left and the chart
    // itself on the right — occupies the same footprint the chart alone
    // used to (95% width, 65% height). "Don't worry about the x axis":
    // this app only adds a Y-axis scale, per the request that introduced
    // it — no x-axis (time) labels are added.
    lv_obj_t *chart_row = lv_obj_create(s_screen);
    lv_obj_set_size(chart_row, lv_pct(95), lv_pct(65));
    lv_obj_set_style_pad_all(chart_row, 0, 0);
    lv_obj_set_style_border_width(chart_row, 0, 0);
    lv_obj_set_style_bg_opa(chart_row, LV_OPA_TRANSP, 0);
    lv_obj_set_flex_flow(chart_row, LV_FLEX_FLOW_ROW);
    // LVGL v8's flex align enum has no "stretch" value — axis_col and
    // s_chart each get an explicit lv_pct(100) height below instead, so
    // they already fill chart_row's full height regardless of this
    // cross-axis alignment choice; START is used here for no particular
    // reason beyond it being the default.
    lv_obj_set_flex_align(chart_row, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START);

    // Y-axis scale column: AXIS_LABEL_COUNT labels, evenly spaced from
    // top (highest value) to bottom (lowest) via
    // LV_FLEX_ALIGN_SPACE_BETWEEN — see apply_points_to_chart()'s doc
    // comment for why this lines up with the chart's own linear
    // min-to-max normalization. Text starts empty; the
    // apply_points_to_chart() call below fills it in immediately from
    // whatever's cached.
    lv_obj_t *axis_col = lv_obj_create(chart_row);
    lv_obj_set_size(axis_col, AXIS_COL_WIDTH, lv_pct(100));
    lv_obj_set_style_pad_all(axis_col, 2, 0);
    lv_obj_set_style_border_width(axis_col, 0, 0);
    lv_obj_set_style_bg_opa(axis_col, LV_OPA_TRANSP, 0);
    lv_obj_set_flex_flow(axis_col, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(axis_col, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_END);
    for (int i = 0; i < AXIS_LABEL_COUNT; i++) {
        s_axis_labels[i] = lv_label_create(axis_col);
        lv_obj_set_style_text_font(s_axis_labels[i], &sensecap_latin_14, 0);
        lv_label_set_text(s_axis_labels[i], "");
    }

    s_chart = lv_chart_create(chart_row);
    lv_obj_set_flex_grow(s_chart, 1); // fills the width left over after axis_col's fixed width
    lv_obj_set_height(s_chart, lv_pct(100));
    lv_chart_set_type(s_chart, LV_CHART_TYPE_LINE);
    lv_chart_set_update_mode(s_chart, LV_CHART_UPDATE_MODE_CIRCULAR);
    s_series = lv_chart_add_series(s_chart, lv_palette_main(LV_PALETTE_BLUE), LV_CHART_AXIS_PRIMARY_Y);
    // Zoomed in, the chart is wider than the screen and scrolls
    // sideways by touch drag; never vertically (only X is zoomed).
    lv_obj_set_scroll_dir(s_chart, LV_DIR_HOR);
    lv_obj_add_event_cb(s_chart, chart_scroll_cb, LV_EVENT_SCROLL, NULL);
    update_zoom_buttons();

    lv_scr_load(s_screen);

    // No fetch/sample triggered here — history is kept continuously up
    // to date in the background, either by net/history_cache.h's
    // history_cache_refresh() (a real SenseCAP/Air Quality reading, a
    // network fetch) or sensor/onboard_sensor_history.h's
    // onboard_sensor_history_sample() (an onboard-sensor reading, a
    // local sample — see is_onboard above) — both called from
    // app_main.c's refresh_timer_cb()/refresh_task() on the same
    // 5-minute cadence as the dashboard tiles. This just shows whatever
    // the right source already has cached, instantly, with no loading
    // delay, regardless of which one that is.
    //
    // static (not stack-local): at MAX_CHART_POINTS (up to 288, see that
    // macro's own doc comment) this array is a few KB, comfortably
    // affordable as a one-off static allocation but not something this
    // app risks putting on a stack frame — see indicator/README.md's
    // "Fixed after first hardware test" bug 3 for why a stack-sized
    // assumption like that has bitten this app for real before.
    static sensecap_history_point_t points[MAX_CHART_POINTS];
    size_t count = 0;
    if (is_onboard) {
        onboard_sensor_history_get(measurement_id, points, MAX_CHART_POINTS, &count);
    } else if (strcmp(measurement_id, RAIN_ACCUMULATION_MEASUREMENT_ID) == 0) {
        // Rain also needs the cumulative behind each point for its "Total"
        // (see s_rain_cumulative), read in the same locked copy as the
        // points so the two line up. Its buffer is allocated from PSRAM
        // on first use and kept for the life of the program (charts open
        // and close repeatedly; this is MAX_CHART_POINTS doubles, ~2.4KB,
        // which would otherwise land in scarce internal DRAM as a static
        // array). If that allocation fails, the chart still shows
        // normally, just without the Total.
        static double *cumulative = NULL;
        if (cumulative == NULL) {
            cumulative = heap_caps_malloc(MAX_CHART_POINTS * sizeof(double), MALLOC_CAP_SPIRAM);
        }
        if (cumulative != NULL) {
            bool has_cumulative = false;
            history_cache_get_rain(points, cumulative, MAX_CHART_POINTS, &count, &has_cumulative);
            s_rain_cumulative = has_cumulative ? cumulative : NULL;
        } else {
            ESP_LOGW(TAG, "chart: no memory for rain cumulative; showing rain without its total");
            history_cache_get(measurement_id, points, MAX_CHART_POINTS, &count);
        }
    } else {
        history_cache_get(measurement_id, points, MAX_CHART_POINTS, &count);
    }
    apply_points_to_chart(points, count, measurement_id);
}
