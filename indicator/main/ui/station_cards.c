#include "station_cards.h"

#include <math.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#include "esp_heap_caps.h"
#include "format/astronomy.h"
#include "format/derived.h"
#include "format/unit_preferences.h"
#include "format/i18n.h"
#include "fonts/sensecap_fonts.h"

// Wind rose canvas size, pixels (square). Fixed.
#define ROSE_SIZE 170
// Moon disc canvas size, pixels (square). Fixed.
#define MOON_SIZE 40
// Top padding of each card page, pixels: clears the dashboard's floating
// date/time box (top-left, y 4 to ~32) and settings button (top-right,
// y 4 to 44), which otherwise sit over the card titles. Fixed; must stay
// at least 44 (the settings button's bottom edge) plus a small gap.
#define PAGE_TOP_INSET 48
// Fraction of each 22.5° sector the rose's wedges fill (the rest is a
// gap between neighbours). Fixed.
#define ROSE_WEDGE_FILL 0.85

// Speed band colours, light blue to deep purple (same ramp as the web page).
static const uint32_t BAND_COLORS[WIND_ROSE_BANDS] = {0x9ECAE1, 0x4292C6, 0x2171B5, 0x6A51A3, 0x3F007D};

// A card: a bordered flex column with a title. parent: the page.
// title: static or copied text. Returns: the card's content object.
static lv_obj_t *create_card(lv_obj_t *parent, const char *title)
{
    lv_obj_t *card = lv_obj_create(parent);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_all(card, 8, 0);
    lv_obj_set_style_pad_row(card, 2, 0);
    lv_obj_set_flex_grow(card, 1);
    lv_obj_set_height(card, lv_pct(100));
    lv_obj_t *label = lv_label_create(card);
    lv_label_set_text(label, tr(title));
    lv_obj_set_style_text_font(label, &sensecap_latin_24, 0);
    return card;
}

// One "label ... value" row. card: from create_card(); label/value: text.
static void add_row(lv_obj_t *card, const char *label, const char *value)
{
    lv_obj_t *row = lv_obj_create(card);
    lv_obj_remove_style_all(row);
    lv_obj_set_size(row, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(row, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_t *l = lv_label_create(row);
    lv_label_set_text(l, tr(label));
    lv_obj_set_style_text_opa(l, LV_OPA_70, 0);
    lv_obj_t *v = lv_label_create(row);
    lv_label_set_text(v, value);
}

// A small dimmed note. card: from create_card(); text: the note.
static void add_note(lv_obj_t *card, const char *text)
{
    lv_obj_t *l = lv_label_create(card);
    lv_label_set_text(l, tr(text));
    lv_obj_set_width(l, lv_pct(100));
    lv_label_set_long_mode(l, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_opa(l, LV_OPA_50, 0);
}

// A page in the tileview, laid out as a row of cards.
static lv_obj_t *create_page(lv_obj_t *tileview, int column)
{
    lv_obj_t *page = lv_tileview_add_tile(tileview, column, 0, LV_DIR_HOR);
    lv_obj_set_flex_flow(page, LV_FLEX_FLOW_ROW);
    lv_obj_set_style_pad_all(page, 4, 0);
    lv_obj_set_style_pad_top(page, PAGE_TOP_INSET, 0);
    lv_obj_set_style_pad_column(page, 4, 0);
    return page;
}

// "HH:MM" local time of a real timestamp into `out` (≥ 6 bytes).
static void format_time(time_t t, long offset, char *out, size_t size)
{
    time_t local = t + offset;
    struct tm tm;
    gmtime_r(&local, &tm);
    strftime(out, size, "%H:%M", &tm);
}

// A temperature (°C) in the user's unit, e.g. "64.2 °F".
static void format_temp(double c, char *out, size_t size)
{
    double v;
    const char *unit;
    unit_preferences_apply("4097", c, "\xC2\xB0" "C", &v, &unit);
    snprintf(out, size, "%.1f %s", v, unit);
}

// A speed (m/s) in the user's unit, e.g. "12.3 kn".
static void format_speed(double mps, char *out, size_t size)
{
    double v;
    const char *unit;
    unit_preferences_apply("4191", mps, "m/s", &v, &unit);
    snprintf(out, size, "%.1f %s", v, unit);
}

// Whether temperatures are shown in °F (degree days follow it).
static bool fahrenheit(void)
{
    double v;
    const char *unit;
    unit_preferences_apply("4097", 0, "", &v, &unit);
    return strstr(unit, "F") != NULL;
}

// "heating / cooling" degree days in the display unit (°C·d ×9/5 for °F).
static void format_degree_days(double heating, double cooling, char *out, size_t size)
{
    double k = fahrenheit() ? 9.0 / 5.0 : 1.0;
    snprintf(out, size, "%.1f / %.1f", heating * k, cooling * k);
}

// Frees a canvas's pixel buffer when the canvas is deleted.
static void free_canvas_buffer(lv_event_t *e)
{
    heap_caps_free(lv_event_get_user_data(e));
}

// A transparent ARGB canvas whose buffer lives in PSRAM.
// Returns: the canvas, or NULL if the buffer couldn't be allocated.
static lv_obj_t *create_canvas(lv_obj_t *parent, int size)
{
    void *buf = heap_caps_malloc(LV_CANVAS_BUF_SIZE_TRUE_COLOR_ALPHA(size, size), MALLOC_CAP_SPIRAM);
    if (buf == NULL) return NULL;
    lv_obj_t *canvas = lv_canvas_create(parent);
    lv_canvas_set_buffer(canvas, buf, size, size, LV_IMG_CF_TRUE_COLOR_ALPHA);
    lv_canvas_fill_bg(canvas, lv_color_black(), LV_OPA_TRANSP);
    lv_obj_add_event_cb(canvas, free_canvas_buffer, LV_EVENT_DELETE, buf);
    return canvas;
}

// Draws the moon's lit part: a pixel is lit when its signed distance
// toward the lit side passes the terminator, cos(elongation) × half-chord.
static void draw_moon(lv_obj_t *parent, const astronomy_moon_phase_t *phase)
{
    lv_obj_t *canvas = create_canvas(parent, MOON_SIZE);
    if (canvas == NULL) return;
    double r = MOON_SIZE / 2.0, k = cos(phase->elongation * M_PI / 180);
    for (int y = 0; y < MOON_SIZE; y++) {
        for (int x = 0; x < MOON_SIZE; x++) {
            double u = (x + 0.5 - r) / r, v = (y + 0.5 - r) / r;
            if (u * u + v * v > 1) continue;
            bool lit = (phase->waxing ? u : -u) > k * sqrt(1 - v * v);
            lv_canvas_set_px_color(canvas, x, y, lv_color_hex(lit ? 0xF2EED8 : 0x444855));
            lv_canvas_set_px_opa(canvas, x, y, LV_OPA_COVER);
        }
    }
}

// The Sun & Moon card. Needs a position.
static void add_sun_moon(lv_obj_t *page, const station_cards_data_t *d)
{
    astronomy_day_summary_t s;
    astronomy_summary(d->latitude, d->longitude, time(NULL), d->utc_offset_s, &s);
    lv_obj_t *card = create_card(page, "Sun & Moon");
    char a[16], b[16], text[40];
    if (s.sun.up_all_day || s.sun.down_all_day) {
        add_row(card, "Sun", tr(s.sun.up_all_day ? "Up all day" : "Down all day"));
    } else {
        strcpy(a, "-");
        strcpy(b, "-");
        if (s.sun.has_rise) format_time(s.sun.rise, d->utc_offset_s, a, sizeof(a));
        if (s.sun.has_set) format_time(s.sun.set, d->utc_offset_s, b, sizeof(b));
        add_row(card, "Sunrise", a);
        add_row(card, "Sunset", b);
    }
    if (s.has_day_length) {
        snprintf(text, sizeof(text), tr("%ldh %02ldm"), s.day_length_s / 3600, (s.day_length_s % 3600) / 60);
        add_row(card, "Day length", text);
    }
    if (s.moon.up_all_day || s.moon.down_all_day) {
        add_row(card, "Moon", tr(s.moon.up_all_day ? "Up all day" : "Down all day"));
    } else {
        strcpy(a, "-");
        strcpy(b, "-");
        if (s.moon.has_rise) format_time(s.moon.rise, d->utc_offset_s, a, sizeof(a));
        if (s.moon.has_set) format_time(s.moon.set, d->utc_offset_s, b, sizeof(b));
        add_row(card, "Moonrise", a);
        add_row(card, "Moonset", b);
    }
    lv_obj_t *phase_row = lv_obj_create(card);
    lv_obj_remove_style_all(phase_row);
    lv_obj_set_size(phase_row, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(phase_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(phase_row, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_column(phase_row, 8, 0);
    lv_obj_set_style_pad_ver(phase_row, 4, 0);
    draw_moon(phase_row, &s.phase);
    lv_obj_t *name = lv_label_create(phase_row);
    char lit_format[48]; // the phase name, then the translated "%d%% lit"
    snprintf(lit_format, sizeof(lit_format), "%%s\n%s", tr("%d%% lit"));
    lv_label_set_text_fmt(name, lit_format, tr(s.phase.name), (int)lround(s.phase.illumination * 100));
    day_records_format_day(day_records_day_number(s.next_full, d->utc_offset_s), 0, a, sizeof(a));
    day_records_format_day(day_records_day_number(s.next_new, d->utc_offset_s), 0, b, sizeof(b));
    // day_records_format_day() appends the year when it differs from
    // `today` (0 = 1970), so trim it back off.
    char *comma = strchr(a, ',');
    if (comma) *comma = '\0';
    comma = strchr(b, ',');
    if (comma) *comma = '\0';
    add_row(card, "Full moon", a);
    add_row(card, "New moon", b);
}

// The Derived card. Returns: false (nothing added) when nothing applies.
static bool add_derived(lv_obj_t *page, const station_cards_data_t *d)
{
    double hi = 0, wc = 0;
    bool has_hi = d->has_air && d->has_humidity && derived_heat_index_c(d->air_c, d->humidity, &hi);
    bool has_wc = d->has_air && d->has_wind && derived_wind_chill_c(d->air_c, d->wind_mps, &wc);
    if (!has_hi && !has_wc && !d->has_temp_range && d->records.day_count == 0) return false;
    lv_obj_t *card = create_card(page, "Derived");
    char text[40];
    if (has_hi) { format_temp(hi, text, sizeof(text)); add_row(card, "Heat index", text); }
    if (has_wc) { format_temp(wc, text, sizeof(text)); add_row(card, "Wind chill", text); }
    if (d->has_temp_range) {
        double heating, cooling;
        derived_degree_days(d->temp_min_c, d->temp_max_c, &heating, &cooling);
        format_degree_days(heating, cooling, text, sizeof(text));
        add_row(card, "Deg. days 24h", text);
        if (d->has_position) {
            time_t local = time(NULL) + d->utc_offset_s;
            struct tm tm;
            gmtime_r(&local, &tm);
            double et0 = derived_hargreaves_et0(d->temp_min_c, d->temp_max_c, d->latitude, tm.tm_yday + 1);
            snprintf(text, sizeof(text), tr("%.1f mm/day"), et0);
            add_row(card, "ET0", text);
        }
    }
    if (d->records.day_count > 0) {
        format_degree_days(d->records.month_heating, d->records.month_cooling, text, sizeof(text));
        add_row(card, "Deg. days month", text);
    }
    add_note(card, fahrenheit() ? "Degree days: heating / cooling, \xC2\xB0" "F, 65 \xC2\xB0" "F base."
                                : "Degree days: heating / cooling, \xC2\xB0" "C, 18.3 \xC2\xB0" "C base.");
    return true;
}

// The Records card. Returns: false when no day has data yet.
static bool add_records(lv_obj_t *page, const station_cards_data_t *d)
{
    const station_records_t *r = &d->records;
    if (r->day_count == 0) return false;
    int32_t today = day_records_day_number(time(NULL), d->utc_offset_s);
    lv_obj_t *card = create_card(page, "Records");
    char value[32], day[24], label[48];
    if (r->high.valid) {
        format_temp(r->high.value, value, sizeof(value));
        day_records_format_day(r->high.day, today, day, sizeof(day));
        snprintf(label, sizeof(label), tr("High (%s)"), day);
        add_row(card, label, value);
    }
    if (r->low.valid) {
        format_temp(r->low.value, value, sizeof(value));
        day_records_format_day(r->low.day, today, day, sizeof(day));
        snprintf(label, sizeof(label), tr("Low (%s)"), day);
        add_row(card, label, value);
    }
    if (r->gust.valid) {
        format_speed(r->gust.value, value, sizeof(value));
        day_records_format_day(r->gust.day, today, day, sizeof(day));
        snprintf(label, sizeof(label), tr("Gust (%s)"), day);
        add_row(card, label, value);
    }
    if (r->wettest.valid) {
        snprintf(value, sizeof(value), "%.1f mm", r->wettest.value);
        day_records_format_day(r->wettest.day, today, day, sizeof(day));
        snprintf(label, sizeof(label), tr("Wettest (%s)"), day);
        add_row(card, label, value);
    }
    day_records_format_day(r->since_day, today, day, sizeof(day));
    snprintf(label, sizeof(label), tr(r->day_count == 1 ? "%d day since %s." : "%d days since %s."), r->day_count, day);
    add_note(card, label);
    return true;
}

// The Wind Rose card. Returns: false without any non-calm readings.
static bool add_wind_rose(lv_obj_t *page, const station_cards_data_t *d)
{
    const wind_rose_t *rose = &d->rose;
    int prevailing = wind_rose_prevailing_sector(rose);
    if (prevailing < 0) return false;
    lv_obj_t *card = create_card(page, "Wind Rose 24h");
    lv_obj_set_flex_align(card, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    int max = 0;
    for (int s = 0; s < WIND_ROSE_SECTORS; s++) {
        int total = 0;
        for (int b = 0; b < WIND_ROSE_BANDS; b++) total += rose->counts[s][b];
        if (total > max) max = total;
    }
    lv_obj_t *canvas = create_canvas(card, ROSE_SIZE);
    if (canvas != NULL) {
        const double c = ROSE_SIZE / 2.0, radius = c - 2, width = 360.0 / WIND_ROSE_SECTORS;
        for (int y = 0; y < ROSE_SIZE; y++) {
            for (int x = 0; x < ROSE_SIZE; x++) {
                double dx = x + 0.5 - c, dy = y + 0.5 - c;
                double dist = sqrt(dx * dx + dy * dy) / radius;
                if (dist > 1) continue;
                // Compass bearing of the pixel, clockwise from north.
                double bearing = fmod(atan2(dx, -dy) * 180 / M_PI + 360, 360);
                int sector = (int)((bearing + width / 2) / width) % WIND_ROSE_SECTORS;
                double offset = fabs(fmod(bearing - sector * width + 540, 360) - 180);
                bool ring = fabs(dist - 0.5) < 0.006 || dist > 0.994;
                if (offset <= width / 2 * ROSE_WEDGE_FILL) {
                    double cumulative = 0;
                    for (int b = 0; b < WIND_ROSE_BANDS; b++) {
                        cumulative += rose->counts[sector][b];
                        if (dist <= cumulative / max) {
                            lv_canvas_set_px_color(canvas, x, y, lv_color_hex(BAND_COLORS[b]));
                            lv_canvas_set_px_opa(canvas, x, y, LV_OPA_COVER);
                            ring = false;
                            break;
                        }
                    }
                }
                if (ring) {
                    lv_canvas_set_px_color(canvas, x, y, lv_color_hex(0x888888));
                    lv_canvas_set_px_opa(canvas, x, y, LV_OPA_50);
                }
            }
        }
    }
    char text[40];
    snprintf(text, sizeof(text), tr("From %s"), tr(WIND_ROSE_SECTOR_NAMES[prevailing]));
    add_row(card, "Prevailing", text);
    snprintf(text, sizeof(text), "%d%%", rose->total > 0 ? (int)lround(100.0 * rose->calm / rose->total) : 0);
    add_row(card, "Calm", text);
    // Band legend: the lower edge of each band, in the user's speed unit.
    lv_obj_t *legend = lv_obj_create(card);
    lv_obj_remove_style_all(legend);
    lv_obj_set_size(legend, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(legend, LV_FLEX_FLOW_ROW_WRAP);
    lv_obj_set_style_pad_column(legend, 6, 0);
    for (int b = 0; b < WIND_ROSE_BANDS; b++) {
        double v;
        const char *unit;
        unit_preferences_apply("4105", WIND_ROSE_BAND_EDGES_MPS[b], "m/s", &v, &unit);
        lv_obj_t *swatch = lv_label_create(legend);
        // libc snprintf, not lv_label_set_text_fmt: LVGL's own printf is
        // built without float support (CONFIG_LV_SPRINTF_USE_FLOAT off), so
        // "%.0f" there skips the double and the following "%s" reads half
        // of it as a pointer — a LoadStoreError panic on every refresh.
        char edge[24];
        snprintf(edge, sizeof(edge), "%s%.0f%s", b == WIND_ROSE_BANDS - 1 ? ">" : "", v, b == WIND_ROSE_BANDS - 1 ? unit : "+");
        lv_label_set_text(swatch, edge);
        lv_obj_set_style_text_color(swatch, lv_color_hex(BAND_COLORS[b]), 0);
    }
    return true;
}

// Deletes a page that ended up with no cards.
// page: a page from create_page(). Returns: true if it was kept.
static bool keep_if_filled(lv_obj_t *page)
{
    if (lv_obj_get_child_cnt(page) > 0) return true;
    lv_obj_del(page);
    return false;
}

// See station_cards.h for this function's full contract.
int station_cards_add_pages(lv_obj_t *tileview, int first_column, const station_cards_data_t *data)
{
    int pages = 0;
    lv_obj_t *page = create_page(tileview, first_column + pages);
    if (data->has_position) add_sun_moon(page, data);
    add_derived(page, data);
    if (keep_if_filled(page)) pages++;
    page = create_page(tileview, first_column + pages);
    add_records(page, data);
    add_wind_rose(page, data);
    if (keep_if_filled(page)) pages++;
    return pages;
}
