#include "dashboard_tileview.h"

#include <stdio.h>
#include <string.h>
#include <time.h>
#include <limits.h>
#include "tile.h"
#include "history_chart.h"
#include "settings_screen.h"
#include "../format/measurement.h"
#include "../format/unit_preferences.h"
#include "../format/local_time.h"
#include "../format/feels_like.h"
#include "../format/station_health.h"
#include "../sensor/onboard_sensor.h"
#include "../storage/tile_order_store.h"
#include "format/i18n.h"
#include "fonts/sensecap_fonts.h"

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

// The station-card data from the last dashboard_tileview_set_cards(),
// replayed by every rebuild_tiles(); only valid when s_has_cards.
static station_cards_data_t s_cards;
// Whether s_cards has been set yet (false until the first refresh
// cycle's cards arrive).
static bool s_has_cards = false;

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

// Every tile card the last rebuild_tiles() created (SenseCAP readings, Air
// Quality, onboard sensors), so dashboard_tileview_refresh_extremes() can
// update their low/high lines without rebuilding the grid. Capacity:
// every cached reading + Air Quality + the 4 onboard tiles. Cleared and
// refilled by rebuild_tiles(); s_tile_card_count is in
// [0, MAX_TILE_CARDS].
#define MAX_TILE_CARDS (MAX_CACHED_READINGS + 1 + 4)
static lv_obj_t *s_tile_cards[MAX_TILE_CARDS];
static size_t s_tile_card_count = 0;

// One row of Settings → Tile Order's list: every tile the last
// rebuild_tiles() placed *or* left off because it's hidden, in display
// order — hidden tiles have no card to read their ID/title from, so they
// are copied here. Capacity and count as s_tile_cards'.
typedef struct {
    // The tile's ID (measurement_id, TILE_AIR_QUALITY_ID, or an onboard
    // "indoor_..." sentinel), NUL-terminated.
    char id[SENSECAP_MEASUREMENT_ID_MAX];
    // Its title as drawn on the tile (icon glyph, two spaces, name),
    // NUL-terminated.
    char title[SENSECAP_READING_LABEL_MAX + 16];
    // Whether it's switched off (storage/tile_order_store.h).
    bool hidden;
} listed_tile_t;
static listed_tile_t s_listed_tiles[MAX_TILE_CARDS];
static size_t s_listed_tile_count = 0;

// The station's most recent SenseCAP status (online/battery), and whether
// one has arrived yet — set by dashboard_tileview_set_station_status(),
// read by update_station_warnings().
static sensecap_station_status_t s_station_status;
static bool s_has_station_status = false;

// The floating station-warning banner (bottom-center), its label, or NULL
// before dashboard_tileview_create(). Hidden while there's nothing to warn
// about. A sibling of s_tileview like the date/time box, so it survives
// tile rebuilds.
static lv_obj_t *s_warning_box = NULL;
static lv_obj_t *s_warning_label = NULL;

// Recomputes the station warnings (format/station_health.h) from the
// newest cached reading's time and the last station status, and shows or
// hides the banner. Called on every dashboard update, every status
// update, and every DATETIME_LABEL_REFRESH_MS (so "no new readings"
// appears on time between refreshes — and also when refreshes are
// failing outright, since the cached readings then simply age).
// Takes no arguments. LVGL task (or display_lvgl_lock() held).
// Returns: nothing (void).
static void update_station_warnings(void)
{
    if (s_warning_label == NULL) {
        return;
    }
    time_t latest = 0;
    for (size_t i = 0; i < s_cached_reading_count; i++) {
        if (s_cached_readings[i].time > latest) latest = s_cached_readings[i].time;
    }
    time_t now = time(NULL);
    char text[160];
    size_t count = station_health_format(text, sizeof(text), latest, s_has_station_status ? &s_station_status : NULL,
                                         now, (long)(local_time_now() - now));
    if (count == 0) {
        lv_obj_add_flag(s_warning_box, LV_OBJ_FLAG_HIDDEN);
    } else {
        lv_label_set_text(s_warning_label, text);
        lv_obj_clear_flag(s_warning_box, LV_OBJ_FLAG_HIDDEN);
    }
}

// Records a just-created tile card in s_tile_cards (silently ignored if
// somehow full — it would only miss a low/high refresh, never crash).
// card: the tile card; must not be NULL.
// Returns: nothing (void).
static void track_tile_card(lv_obj_t *card)
{
    if (s_tile_card_count < MAX_TILE_CARDS) {
        s_tile_cards[s_tile_card_count++] = card;
    }
}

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
    char pattern[16]; // the language's numeric date (see format/i18n.h), then the time
    snprintf(pattern, sizeof(pattern), "%s %%H:%%M", i18n_numeric_date_format(true));
    char text[16]; // "mm/dd/yy HH:MM" is 14 chars + NUL, with headroom
    strftime(text, sizeof(text), pattern, &now_tm);
    lv_label_set_text(s_datetime_label, text);
    update_station_warnings(); // same cadence — see that function's doc comment
}

// The four onboard-sensor tiles' card objects, indexed by
// onboard_sensor_kind_t — created by rebuild_tiles() (appended after the
// Air Quality tile, always shown regardless of what SenseCAP itself
// reports, since these come from this device's own onboard hardware, not
// from a fetch — see sensor/onboard_sensor.h), and updated in place by
// onboard_sensor_refresh_cb() below on its own short interval,
// independent of the 5-minute SenseCAP/Open-Meteo refresh cycle that
// rebuild_tiles() itself normally runs on. NULL for any slot not yet
// created (before the first dashboard_tileview_update()/
// dashboard_tileview_refresh_display() call, or momentarily during a
// rebuild — both of which onboard_sensor_refresh_cb() below guards
// against). Never raced against rebuild_tiles()'s own writes to this
// array: both it and this file's lv_timer callbacks only ever run on
// lvgl_task (LVGL's own single-threaded timer/event dispatch), never
// concurrently with each other.
static lv_obj_t *s_onboard_tiles[4] = {NULL, NULL, NULL, NULL};

// Interval, in milliseconds, between onboard-sensor tile refreshes —
// deliberately independent of, and much shorter than,
// DATETIME_LABEL_REFRESH_MS/the 5-minute SenseCAP refresh cycle: these
// four tiles' data arrives continuously over sensor/onboard_sensor.h's
// UART link (see that header's doc comment), not on SenseCAP's own
// ~5-minute cadence, so there's no reason to make a user wait that long
// to see a fresher indoor CO2/TVOC/temperature/humidity reading. Fixed
// at 3000 (3 seconds) — cheap to poll (see onboard_sensor_refresh_cb()'s
// doc comment: an in-place label update, no LVGL object
// creation/deletion, no network I/O), and roughly matches the onboard
// SCD41's own real-world sampling cadence, so polling faster wouldn't
// actually show newer data most of the time anyway.
#define ONBOARD_SENSOR_REFRESH_MS 3000

// lv_timer callback: rewrites all four onboard-sensor tiles' value
// labels in place from sensor/onboard_sensor.h's latest snapshot —
// deliberately does NOT call rebuild_tiles() (which would flicker/reset
// every tile's scroll position, including all the SenseCAP-driven ones,
// far too often for what's really just a handful of label updates) —
// mirrors update_datetime_label()'s own "just rewrite text in place, on
// my own timer" approach, generalized to four tiles instead of one
// label. A NULL entry in s_onboard_tiles (no rebuild_tiles() call has
// happened yet) is silently skipped rather than treated as an error.
// timer: the lv_timer_t that fired; unused (this app only has one such
// timer for onboard-sensor tiles).
// Returns: nothing (void) — matches lv_timer_cb_t's signature.
static void onboard_sensor_refresh_cb(lv_timer_t *timer)
{
    (void)timer;
    onboard_sensor_data_t data;
    onboard_sensor_get(&data);

    if (s_onboard_tiles[ONBOARD_SENSOR_CO2] != NULL) {
        tile_update_onboard_sensor(s_onboard_tiles[ONBOARD_SENSOR_CO2], ONBOARD_SENSOR_CO2, data.co2_ppm,
                                    data.co2_valid);
    }
    if (s_onboard_tiles[ONBOARD_SENSOR_TVOC] != NULL) {
        tile_update_onboard_sensor(s_onboard_tiles[ONBOARD_SENSOR_TVOC], ONBOARD_SENSOR_TVOC, data.tvoc_index,
                                    data.tvoc_valid);
    }
    if (s_onboard_tiles[ONBOARD_SENSOR_TEMPERATURE] != NULL) {
        tile_update_onboard_sensor(s_onboard_tiles[ONBOARD_SENSOR_TEMPERATURE], ONBOARD_SENSOR_TEMPERATURE,
                                    data.temp_c, data.temp_valid);
    }
    if (s_onboard_tiles[ONBOARD_SENSOR_HUMIDITY] != NULL) {
        tile_update_onboard_sensor(s_onboard_tiles[ONBOARD_SENSOR_HUMIDITY], ONBOARD_SENSOR_HUMIDITY,
                                    data.humidity_pct, data.humidity_valid);
    }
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
// history chart. The card created by tile_create()/tile_create_air_quality()/
// tile_create_onboard_sensor() is itself a separate clickable object
// sitting on top of its grid cell (LVGL hit-tests to the deepest
// clickable object under a touch point, so a tap landing on the card's
// own visible content — the normal case — is what this needs to handle
// directly, not a handler on some ancestor).
// e: the LVGL click event; its target (via lv_event_get_target()) is the
// card that was tapped. Must not be NULL, and its target must be a tile
// card created by tile_create()/tile_create_air_quality()/
// tile_create_onboard_sensor() (always true for events reaching this
// handler, since it's only ever attached to such cards).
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

// Which kind of tile one tile_entry_t describes — decides which
// tile_create*() function builds it and where its data comes from.
typedef enum {
    // A SenseCAP reading; tile_entry_t.index is into s_cached_readings.
    TILE_KIND_READING = 0,
    // The Air Quality tile (s_cached_air_quality); index unused.
    TILE_KIND_AIR_QUALITY = 1,
    // An onboard-sensor tile; index is its onboard_sensor_kind_t.
    TILE_KIND_ONBOARD = 2,
} tile_kind_t;

// One tile to place on the dashboard, with everything rebuild_tiles()
// needs to sort it into display order before creating it.
typedef struct {
    // What builds this tile — see tile_kind_t.
    tile_kind_t kind;
    // Index into this kind's data (see tile_kind_t's per-value notes).
    size_t index;
    // The tile's ID (measurement_id, TILE_AIR_QUALITY_ID, or an onboard
    // "indoor_..." sentinel); points at storage that outlives the sort.
    const char *id;
    // Its position in the user's saved order (storage/tile_order_store.h),
    // or INT_MAX when it isn't in it — saved tiles sort first.
    int saved_rank;
    // Its place in the default order within its kind: the measurement's
    // priority (measurement_priority_rank(), INT_MAX if unknown) for a
    // reading, 0 for Air Quality, the onboard_sensor_kind_t for an onboard
    // tile. The kind itself orders the groups: readings, then Air Quality,
    // then the onboard tiles — the order before tile ordering existed.
    int default_rank;
} tile_entry_t;

// Most tiles one rebuild can place: every cached reading, Air Quality, and
// the four onboard tiles. Same value as MAX_TILE_CARDS.
#define MAX_TILE_ENTRIES (MAX_CACHED_READINGS + 1 + 4)

// Whether tile `a` belongs before tile `b` on the dashboard: by saved
// position, then kind, then default rank within the kind, then ID.
// a, b: the two entries to compare; must not be NULL.
// Returns: true if `a` sorts strictly before `b`.
static bool tile_entry_before(const tile_entry_t *a, const tile_entry_t *b)
{
    if (a->saved_rank != b->saved_rank) return a->saved_rank < b->saved_rank;
    if (a->kind != b->kind) return a->kind < b->kind;
    if (a->default_rank != b->default_rank) return a->default_rank < b->default_rank;
    return strcmp(a->id, b->id) < 0;
}

// Fills in an entry's saved_rank from the user's saved tile order.
// entry: the entry to update, whose `id` is already set; must not be NULL.
// Returns: nothing (void).
static void set_saved_rank(tile_entry_t *entry)
{
    int saved = tile_order_saved_index(entry->id);
    entry->saved_rank = saved < 0 ? INT_MAX : saved;
}

// Rebuilds every page of s_tileview from s_cached_readings/
// s_cached_reading_count/s_cached_air_quality/s_cached_has_air_quality —
// the shared implementation behind both dashboard_tileview_update()
// (after refreshing the cache with new data) and
// dashboard_tileview_refresh_display() (reusing whatever's already
// cached, e.g. after a unit-preference or tile-order change). Tiles are
// placed in the user's saved order (storage/tile_order_store.h), then the
// default order: readings by measurement_priority_rank(), Air Quality,
// then the four onboard-sensor tiles.
// Takes no arguments (reads this file's own cache statics).
// Returns: nothing (void). Same threading requirement as
// dashboard_tileview_update() (LVGL task, or display_lvgl_lock() held).
static void rebuild_tiles(void)
{
    // The page being viewed, so a background refresh (every 5 minutes,
    // twice: tiles then station cards) doesn't snap the user back to the
    // first page — restored at the end if that page still exists.
    int active_column = 0;
    lv_obj_t *active = lv_tileview_get_tile_act(s_tileview);
    lv_coord_t page_width = lv_obj_get_width(s_tileview);
    if (active != NULL && page_width > 0) {
        active_column = lv_obj_get_x(active) / page_width;
    }

    lv_obj_clean(s_tileview);
    s_tile_card_count = 0; // the cards it listed were just deleted
    s_listed_tile_count = 0;
    // Also just deleted; a hidden onboard tile stays NULL below, which
    // onboard_sensor_refresh_cb() already skips.
    for (int i = 0; i < 4; i++) s_onboard_tiles[i] = NULL;

    // The Temperature tile's feels-like temperature, from the latest
    // temperature/humidity/wind readings (format/feels_like.h).
    bool has_air = false, has_humidity = false, has_wind = false;
    double air_c = 0, humidity = 0, wind_mps = 0;
    for (size_t i = 0; i < s_cached_reading_count; i++) {
        const sensecap_reading_t *r = &s_cached_readings[i];
        if (strcmp(r->measurement_id, "4097") == 0) { has_air = true; air_c = r->value; }
        else if (strcmp(r->measurement_id, "4098") == 0) { has_humidity = true; humidity = r->value; }
        else if (strcmp(r->measurement_id, "4105") == 0) { has_wind = true; wind_mps = r->value; }
    }
    double feels_c = 0;
    bool has_feels = has_air && feels_like_c(air_c, has_humidity, humidity, has_wind, wind_mps, &feels_c);

    // Onboard-sensor readings (see sensor/onboard_sensor.h) — always shown
    // regardless of what SenseCAP reports or whether a position is on
    // file, since they don't come from a fetch at all. Seeded with
    // whatever's been received so far (possibly nothing —
    // tile_create_onboard_sensor() shows its own "no data yet" placeholder
    // then); onboard_sensor_refresh_cb() keeps them current afterward. Each
    // opens a history chart backed by sensor/onboard_sensor_history.h's
    // local rolling 24h history (see ui/history_chart.c).
    onboard_sensor_data_t onboard_data;
    onboard_sensor_get(&onboard_data);
    const onboard_sensor_kind_t onboard_kinds[4] = {
        ONBOARD_SENSOR_CO2,
        ONBOARD_SENSOR_TVOC,
        ONBOARD_SENSOR_TEMPERATURE,
        ONBOARD_SENSOR_HUMIDITY,
    };
    const float onboard_values[4] = {
        onboard_data.co2_ppm,
        onboard_data.tvoc_index,
        onboard_data.temp_c,
        onboard_data.humidity_pct,
    };
    const bool onboard_valid[4] = {
        onboard_data.co2_valid,
        onboard_data.tvoc_valid,
        onboard_data.temp_valid,
        onboard_data.humidity_valid,
    };

    // Every tile to place, then sorted into display order: the user's
    // saved order (Settings → Tile Order) first, then the default order.
    // Insertion sort is plenty for this handful of tiles, and avoids
    // depending on qsort_r (not consistently available across newlib
    // configs).
    tile_entry_t entries[MAX_TILE_ENTRIES];
    size_t count = 0;
    for (size_t i = 0; i < s_cached_reading_count; i++) {
        tile_entry_t *entry = &entries[count++];
        entry->kind = TILE_KIND_READING;
        entry->index = i;
        entry->id = s_cached_readings[i].measurement_id;
        entry->default_rank = measurement_priority_rank(entry->id);
        set_saved_rank(entry);
    }
    if (s_cached_has_air_quality) {
        tile_entry_t *entry = &entries[count++];
        entry->kind = TILE_KIND_AIR_QUALITY;
        entry->index = 0;
        entry->id = TILE_AIR_QUALITY_ID;
        entry->default_rank = 0;
        set_saved_rank(entry);
    }
    for (int i = 0; i < 4; i++) {
        tile_entry_t *entry = &entries[count++];
        entry->kind = TILE_KIND_ONBOARD;
        entry->index = (size_t)i;
        entry->id = tile_onboard_sensor_id(onboard_kinds[i]);
        entry->default_rank = i;
        set_saved_rank(entry);
    }
    for (size_t i = 1; i < count; i++) {
        tile_entry_t key = entries[i];
        size_t j = i;
        while (j > 0 && tile_entry_before(&key, &entries[j - 1])) {
            entries[j] = entries[j - 1];
            j--;
        }
        entries[j] = key;
    }

    // A new page is created every TILES_PER_PAGE-th tile (including the
    // very first) — `page`/`column` persist across iterations so a page
    // never starts back at column 0 partway through.
    lv_obj_t *page = NULL;
    int column = 0;
    int slot_in_page = 0;
    for (size_t i = 0; i < count; i++) {
        const tile_entry_t *entry = &entries[i];

        // Listed on Settings → Tile Order whether shown or hidden.
        bool hidden = tile_order_is_hidden(entry->id);
        if (s_listed_tile_count < MAX_TILE_CARDS) {
            listed_tile_t *listed = &s_listed_tiles[s_listed_tile_count++];
            strncpy(listed->id, entry->id, sizeof(listed->id) - 1);
            listed->id[sizeof(listed->id) - 1] = '\0';
            listed->hidden = hidden;
            switch (entry->kind) {
            case TILE_KIND_READING:
                snprintf(listed->title, sizeof(listed->title), "%s  %s", measurement_lv_symbol(entry->id),
                         tr(s_cached_readings[entry->index].label));
                break;
            case TILE_KIND_AIR_QUALITY:
                snprintf(listed->title, sizeof(listed->title), "%s", tile_air_quality_title());
                break;
            case TILE_KIND_ONBOARD:
            default:
                snprintf(listed->title, sizeof(listed->title), "%s",
                         tile_onboard_sensor_title(onboard_kinds[entry->index]));
                break;
            }
        }
        if (hidden) {
            continue; // no card, and no grid slot used
        }

        if (slot_in_page == 0) {
            page = create_grid_page(s_tileview, column++);
        }
        lv_obj_t *card;
        switch (entry->kind) {
        case TILE_KIND_READING:
            card = tile_create(page, &s_cached_readings[entry->index]);
            if (has_feels && strcmp(entry->id, "4097") == 0) {
                tile_set_feels_like(card, true, feels_c);
            }
            break;
        case TILE_KIND_AIR_QUALITY:
            card = tile_create_air_quality(page, &s_cached_air_quality);
            break;
        case TILE_KIND_ONBOARD:
        default: {
            size_t k = entry->index;
            card = tile_create_onboard_sensor(page, onboard_kinds[k], onboard_values[k], onboard_valid[k]);
            s_onboard_tiles[onboard_kinds[k]] = card;
            break;
        }
        }
        lv_obj_add_event_cb(card, tile_card_click_cb, LV_EVENT_CLICKED, NULL);
        place_in_grid(card, slot_in_page);
        track_tile_card(card);
        slot_in_page = (slot_in_page + 1) % TILES_PER_PAGE;
    }

    // The station cards follow the last tile page.
    if (s_has_cards) {
        station_cards_add_pages(s_tileview, column, &s_cards);
    }

    if (active_column > 0 && (uint32_t)active_column < lv_obj_get_child_cnt(s_tileview)) {
        lv_obj_set_tile_id(s_tileview, (uint32_t)active_column, 0, LV_ANIM_OFF);
    }
}

// See dashboard_tileview.h for this function's full contract.
void dashboard_tileview_set_cards(const station_cards_data_t *cards)
{
    s_cards = *cards;
    s_has_cards = true;
    rebuild_tiles();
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
    lv_obj_set_style_text_font(s_datetime_label, &sensecap_latin_14, 0);
    lv_timer_create(update_datetime_label, DATETIME_LABEL_REFRESH_MS, NULL);

    // Floating station-warning banner, bottom-center — same "sibling of
    // s_tileview" reasoning as the two corner widgets above. Solid orange
    // with dark text so it reads in both Light and Dark appearance; hidden
    // until update_station_warnings() has something to say.
    s_warning_box = lv_obj_create(root);
    lv_obj_set_size(s_warning_box, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    lv_obj_clear_flag(s_warning_box, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_style_pad_all(s_warning_box, 6, 0);
    lv_obj_set_style_radius(s_warning_box, 6, 0);
    lv_obj_set_style_border_width(s_warning_box, 0, 0);
    lv_obj_set_style_bg_color(s_warning_box, lv_palette_main(LV_PALETTE_ORANGE), 0);
    lv_obj_set_style_bg_opa(s_warning_box, LV_OPA_90, 0);
    lv_obj_align(s_warning_box, LV_ALIGN_BOTTOM_MID, 0, -4);
    s_warning_label = lv_label_create(s_warning_box);
    lv_obj_set_style_text_font(s_warning_label, &sensecap_latin_14, 0);
    lv_obj_set_style_text_color(s_warning_label, lv_color_hex(0x1A1A19), 0);
    lv_obj_add_flag(s_warning_box, LV_OBJ_FLAG_HIDDEN);

    update_datetime_label(NULL); // render immediately — don't wait for the first timer tick

    // Onboard-sensor tiles don't exist yet at this point (rebuild_tiles()
    // hasn't run — see s_onboard_tiles' own doc comment for why this
    // timer's own NULL guards make that safe), so there's nothing to
    // render immediately here the way update_datetime_label(NULL) does
    // above; the first tick (ONBOARD_SENSOR_REFRESH_MS after this call)
    // is soon enough.
    lv_timer_create(onboard_sensor_refresh_cb, ONBOARD_SENSOR_REFRESH_MS, NULL);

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
    update_station_warnings();
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
void dashboard_tileview_set_station_status(const sensecap_station_status_t *status)
{
    s_station_status = *status;
    s_has_station_status = true;
    update_station_warnings();
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
size_t dashboard_tileview_tile_count(void)
{
    return s_listed_tile_count;
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
const char *dashboard_tileview_tile_id(size_t index)
{
    return index < s_listed_tile_count ? s_listed_tiles[index].id : NULL;
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
const char *dashboard_tileview_tile_title(size_t index)
{
    return index < s_listed_tile_count ? s_listed_tiles[index].title : NULL;
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
bool dashboard_tileview_tile_hidden(size_t index)
{
    return index < s_listed_tile_count && s_listed_tiles[index].hidden;
}

// See dashboard_tileview.h for this function's full argument/return-value
// contract.
void dashboard_tileview_refresh_extremes(void)
{
    for (size_t i = 0; i < s_tile_card_count; i++) {
        tile_refresh_extremes(s_tile_cards[i]);
    }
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
        if (strcmp(s_cached_readings[i].measurement_id, "4097") == 0) { // Temperature
            unit_preferences_apply("4097", s_cached_readings[i].value, s_cached_readings[i].unit, out_value,
                                    out_unit);
            return true;
        }
    }
    return false;
}
