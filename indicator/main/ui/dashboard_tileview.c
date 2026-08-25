#include "dashboard_tileview.h"

#include <string.h>
#include <time.h>
#include "tile.h"
#include "history_chart.h"
#include "settings_screen.h"
#include "../format/measurement.h"
#include "../format/unit_preferences.h"
#include "../format/local_time.h"

// 3x3 grid of tiles per screen, swipe left/right (LV_DIR_HOR, same as the
// old one-tile-per-page layout) between pages of 9. Requested directly:
// "Organize the display such that 9 tiles are visible on each screen
// (3x3) and a swipe left shows the other tiles."
// Number of grid columns per dashboard page. Fixed at 3; not
// user-configurable. Together with GRID_ROWS this determines
// TILES_PER_PAGE.
#define GRID_COLS 3
// Number of grid rows per dashboard page. Fixed at 3; not
// user-configurable.
#define GRID_ROWS 3
// Number of tiles that fit on one page (GRID_COLS * GRID_ROWS = 9).
// Every 9th tile (0-indexed) starts a new page — see
// dashboard_tileview_update()'s paging loop.
#define TILES_PER_PAGE (GRID_COLS * GRID_ROWS)

// LVGL keeps a pointer to these (lv_obj_set_grid_dsc_array() doesn't
// copy them), so they must outlive every page — file-scope static, not
// stack-local. Three equal-fraction columns/rows exactly fill each page
// regardless of its pixel size. Fixed-size arrays (GRID_COLS/GRID_ROWS
// entries of LV_GRID_FR(1), terminated by LV_GRID_TEMPLATE_LAST); never
// modified after initialization.
static const lv_coord_t GRID_COL_DSC[] = {LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_TEMPLATE_LAST};
static const lv_coord_t GRID_ROW_DSC[] = {LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_TEMPLATE_LAST};

// Capacity, in elements, of the reading cache dashboard_tileview_update()
// fills and dashboard_tileview_refresh_display() replays — matches
// dashboard_tileview.h's documented reading_count valid range, [0, 64];
// readings beyond this count are silently dropped (same as this file's
// own `order[64]` sort-index array).
#define MAX_CACHED_READINGS 64

// The actual swipeable lv_tileview object — a child of the root screen
// dashboard_tileview_create() returns, not the root itself (the root
// also holds the floating settings button, which must survive this
// object's own lv_obj_clean() calls on every refresh). NULL before
// dashboard_tileview_create() runs.
static lv_obj_t *s_tileview = NULL;

// The most recent data passed to dashboard_tileview_update() — cached so
// dashboard_tileview_refresh_display() can redraw the same tiles (e.g.
// after a unit-preference change) without a new network fetch. Mirrors
// dashboard_tileview_update()'s own parameters exactly.
static sensecap_reading_t s_cached_readings[MAX_CACHED_READINGS];
// Number of valid entries in s_cached_readings, in range
// [0, MAX_CACHED_READINGS]. 0 until the first dashboard_tileview_update()
// call.
static size_t s_cached_reading_count = 0;
// The most recently displayed Air Quality reading — only meaningful when
// s_cached_has_air_quality is true.
static air_quality_reading_t s_cached_air_quality;
// Whether s_cached_air_quality holds a real reading to redisplay. False
// until the first dashboard_tileview_update() call with
// has_air_quality == true.
static bool s_cached_has_air_quality = false;

// Interval, in milliseconds, between refreshes of the floating date/time
// label's text. Meaning/range: the label shows minute resolution (no
// seconds — see update_datetime_label()'s doc comment), so anything
// noticeably shorter than 60000 (1 minute) would be wasted work; fixed
// at 30000 (30 seconds) as a safety margin against the label sitting up
// to a full interval stale right after a minute boundary, not because
// sub-minute precision is ever shown. Not user-configurable.
#define DATETIME_LABEL_REFRESH_MS 30000

// The floating date/time label in the dashboard's top-left corner, or
// NULL before dashboard_tileview_create() runs. A sibling of s_tileview
// under the root screen (like the settings button), so it survives
// dashboard_tileview_update()'s tile rebuilds. Its text is (re)computed
// by update_datetime_label() below, both once immediately at creation
// and every DATETIME_LABEL_REFRESH_MS thereafter via an lv_timer.
static lv_obj_t *s_datetime_label = NULL;

// Refreshes s_datetime_label's text to the current wall-clock date/time
// — requested directly: "Display the date and time in the upper left
// and resync the time every hour. The time should be in 24 hour format
// without seconds and the date in mm/dd/yy format." (The hourly resync
// itself is handled independently, in app_main.c's sync_time(); this
// function just displays whatever local_time_now() currently reports,
// however recently it was synced.) Shown in the station's own local
// timezone, not UTC — see format/local_time.h's doc comment for how that
// works without touching this process's own TZ (still pinned to "UTC0"
// for net/http_time.c's ISO-8601 parsing, which must never change).
// Runs both as a direct call (dashboard_tileview_create()'s initial
// render, so the label isn't blank until the first timer tick) and as an
// lv_timer callback — lv_timer callbacks execute on lvgl_task itself
// (inside lv_timer_handler()), so this is safe to call without
// display_lvgl_lock()/unlock() either way, same as any other LVGL event
// callback.
// timer: the lv_timer_t that fired, or NULL for the initial direct call;
// unused either way (this app only has one such timer, so there's
// nothing to distinguish).
// Returns: nothing (void) — matches lv_timer_cb_t's signature.
static void update_datetime_label(lv_timer_t *timer)
{
    (void)timer;
    time_t now = local_time_now();
    struct tm now_tm;
    localtime_r(&now, &now_tm);
    char text[16]; // "mm/dd/yy HH:MM" is 14 chars + NUL, with headroom
    strftime(text, sizeof(text), "%m/%d/%y %H:%M", &now_tm);
    lv_label_set_text(s_datetime_label, text);
}

// LV_EVENT_CLICKED handler for the floating settings-gear button —
// opens the Settings page (Appearance/Temperature/Pressure/Wind Speed).
// e: the LVGL click event; unused (this handler doesn't need any details
// from it beyond the fact that a click happened).
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void settings_btn_cb(lv_event_t *e)
{
    (void)e;
    settings_screen_show();
}

// LV_EVENT_CLICKED handler for one tile's card object — opens that tile's
// history chart. The card created by tile_create()/tile_create_air_quality()
// is itself a separate clickable object sitting on top of its grid cell
// (LVGL hit-tests to the deepest clickable object under a touch point, so
// a tap landing on the card's own visible content — the normal case — is
// what this needs to handle directly, not a handler on some ancestor).
// e: the LVGL click event; its target (via lv_event_get_target()) is the
// card that was tapped. Must not be NULL, and its target must be a tile
// card created by tile_create()/tile_create_air_quality() (always true
// for events reaching this handler, since it's only ever attached to
// such cards).
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void tile_card_click_cb(lv_event_t *e)
{
    lv_obj_t *card = lv_event_get_target(e);
    history_chart_show(tile_measurement_id(card));
}

// One new page (tileview column), laid out as a 3x3 grid ready to receive
// up to TILES_PER_PAGE cards via place_in_grid() below.
// tileview: the lv_tileview object to add this page to; must not be
// NULL.
// column: the new page's 0-based column index within the tileview
// (successive pages get 0, 1, 2, ...; all pages live at row 0 since
// paging is horizontal-only). Valid range: any non-negative int that
// fits LVGL's own tile-column addressing (in practice, at most a handful
// given this device's small reading count).
// Returns: the newly-created page object (non-NULL barring LVGL's own
// out-of-memory failure), already laid out as an empty GRID_COLS x
// GRID_ROWS grid — no tiles placed in it yet.
static lv_obj_t *create_grid_page(lv_obj_t *tileview, int column)
{
    lv_obj_t *page = lv_tileview_add_tile(tileview, column, 0, LV_DIR_HOR);
    lv_obj_set_layout(page, LV_LAYOUT_GRID);
    lv_obj_set_grid_dsc_array(page, GRID_COL_DSC, GRID_ROW_DSC);
    lv_obj_set_style_pad_all(page, 4, 0);
    lv_obj_set_style_pad_row(page, 4, 0);
    lv_obj_set_style_pad_column(page, 4, 0);
    return page;
}

// Places `card` into the (slot / GRID_COLS, slot % GRID_COLS) cell of its
// parent grid page — slot is this card's 0-based position *within its
// own page* (0..TILES_PER_PAGE-1), not its overall index across all pages.
// card: the tile card to place; must not be NULL, and must already be a
// child of the grid page it's being placed into (created via
// lv_obj_create()-family calls with that page as parent).
// slot: this card's 0-based position within its own page. Valid range:
// [0, TILES_PER_PAGE - 1] (i.e. [0, 8]); a value outside this range
// would compute a column/row outside the page's declared 3x3 grid,
// which callers never do.
// Returns: nothing (void).
static void place_in_grid(lv_obj_t *card, int slot)
{
    int col = slot % GRID_COLS;
    int row = slot / GRID_COLS;
    lv_obj_set_grid_cell(card, LV_GRID_ALIGN_STRETCH, col, 1, LV_GRID_ALIGN_STRETCH, row, 1);
}

// Rebuilds every page of s_tileview from s_cached_readings/
// s_cached_reading_count/s_cached_air_quality/s_cached_has_air_quality —
// the shared implementation behind both dashboard_tileview_update()
// (after refreshing the cache with new data) and
// dashboard_tileview_refresh_display() (reusing whatever's already
// cached, e.g. after a unit-preference change).
// Takes no arguments (reads this file's own cache statics).
// Returns: nothing (void). Same threading requirement as
// dashboard_tileview_update() (LVGL task, or display_lvgl_lock() held).
static void rebuild_tiles(void)
{
    lv_obj_clean(s_tileview);

    // Sort indices by tile display order (measurement_priority_rank) —
    // insertion sort is plenty for the handful of channels a real device
    // reports, and avoids depending on qsort_r (not consistently
    // available across newlib configs) for a context-carrying comparator.
    // order[]: holds, after the sort below, the indices into
    // s_cached_readings in tile display order — order[0] is the index of
    // the highest-priority reading.
    size_t order[MAX_CACHED_READINGS];
    size_t count = s_cached_reading_count;
    for (size_t i = 0; i < count; i++) {
        order[i] = i;
    }
    for (size_t i = 1; i < count; i++) {
        size_t key = order[i];
        int key_rank = measurement_priority_rank(s_cached_readings[key].measurement_id);
        size_t j = i;
        while (j > 0 && measurement_priority_rank(s_cached_readings[order[j - 1]].measurement_id) > key_rank) {
            order[j] = order[j - 1];
            j--;
        }
        order[j] = key;
    }

    // A new page is created every TILES_PER_PAGE-th tile (including the
    // very first) — `page`/`column` persist across loop iterations (and
    // across the readings-vs-air-quality boundary below) so a page never
    // starts back at column 0 partway through.
    lv_obj_t *page = NULL;
    int column = 0;
    int slot_in_page = 0;

    for (size_t i = 0; i < count; i++) {
        if (slot_in_page == 0) {
            page = create_grid_page(s_tileview, column++);
        }
        lv_obj_t *card = tile_create(page, &s_cached_readings[order[i]]);
        lv_obj_add_event_cb(card, tile_card_click_cb, LV_EVENT_CLICKED, NULL);
        place_in_grid(card, slot_in_page);
        slot_in_page = (slot_in_page + 1) % TILES_PER_PAGE;
    }

    if (s_cached_has_air_quality) {
        if (slot_in_page == 0) {
            page = create_grid_page(s_tileview, column++);
        }
        lv_obj_t *card = tile_create_air_quality(page, &s_cached_air_quality);
        lv_obj_add_event_cb(card, tile_card_click_cb, LV_EVENT_CLICKED, NULL);
        place_in_grid(card, slot_in_page);
    }
}

// See dashboard_tileview.h for this function's full contract.
lv_obj_t *dashboard_tileview_create(void)
{
    lv_obj_t *root = lv_obj_create(NULL);
    lv_obj_set_style_pad_all(root, 0, 0);
    lv_obj_set_style_border_width(root, 0, 0);

    s_tileview = lv_tileview_create(root);
    lv_obj_set_size(s_tileview, lv_pct(100), lv_pct(100));

    // Floating settings-gear button, added after s_tileview so LVGL
    // (which draws children in the order they were added) renders it on
    // top; aligned to the root's top-right corner so it stays fixed in
    // place regardless of which tileview page is currently scrolled into
    // view (it's a sibling of s_tileview, not one of its scrollable
    // children).
    lv_obj_t *settings_btn = lv_btn_create(root);
    lv_obj_set_size(settings_btn, 40, 40);
    lv_obj_set_style_radius(settings_btn, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_opa(settings_btn, LV_OPA_70, 0);
    lv_obj_align(settings_btn, LV_ALIGN_TOP_RIGHT, -4, 4);
    lv_obj_add_event_cb(settings_btn, settings_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_obj_t *settings_icon = lv_label_create(settings_btn);
    lv_label_set_text(settings_icon, LV_SYMBOL_SETTINGS);
    lv_obj_center(settings_icon);

    // Floating date/time label, top-left — same "sibling of s_tileview,
    // fixed in place across tile rebuilds/pages" reasoning as the
    // settings button above, mirrored to the opposite corner. A plain
    // container (not a button — nothing to tap here) with a translucent
    // background for legibility over whatever tile content sits behind
    // it, matching the settings button's own LV_OPA_70 backing.
    lv_obj_t *datetime_box = lv_obj_create(root);
    lv_obj_set_size(datetime_box, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    lv_obj_clear_flag(datetime_box, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_pad_all(datetime_box, 6, 0);
    lv_obj_set_style_radius(datetime_box, 6, 0);
    lv_obj_set_style_bg_opa(datetime_box, LV_OPA_70, 0);
    lv_obj_align(datetime_box, LV_ALIGN_TOP_LEFT, 4, 4);
    s_datetime_label = lv_label_create(datetime_box);
    lv_obj_set_style_text_font(s_datetime_label, &lv_font_montserrat_14, 0);
    update_datetime_label(NULL); // render immediately — don't wait for the first timer tick
    lv_timer_create(update_datetime_label, DATETIME_LABEL_REFRESH_MS, NULL);

    return root;
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
void dashboard_tileview_update(const sensecap_reading_t *readings, size_t reading_count,
                                const air_quality_reading_t *air_quality, bool has_air_quality)
{
    size_t count = reading_count < MAX_CACHED_READINGS ? reading_count : MAX_CACHED_READINGS;
    if (count > 0) {
        memcpy(s_cached_readings, readings, count * sizeof(sensecap_reading_t));
    }
    s_cached_reading_count = count;
    s_cached_has_air_quality = has_air_quality;
    if (has_air_quality) {
        s_cached_air_quality = *air_quality;
    }

    rebuild_tiles();
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
void dashboard_tileview_refresh_display(void)
{
    rebuild_tiles();
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
bool dashboard_tileview_get_temperature(double *out_value, const char **out_unit)
{
    for (size_t i = 0; i < s_cached_reading_count; i++) {
        if (strcmp(s_cached_readings[i].measurement_id, "4097") == 0) { // Air Temperature
            unit_preferences_apply("4097", s_cached_readings[i].value, s_cached_readings[i].unit, out_value,
                                    out_unit);
            return true;
        }
    }
    return false;
}
