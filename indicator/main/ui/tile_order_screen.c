#include "tile_order_screen.h"

#include <stdint.h>
#include <string.h>
#include "lvgl.h"
#include "dashboard_tileview.h"
#include "../storage/tile_order_store.h"
#include "../net/sensecap_client.h"
#include "format/i18n.h"
#include "fonts/sensecap_fonts.h"

// Most rows this screen shows — one per dashboard tile; matches
// storage/tile_order_store.h's TILE_ORDER_MAX_IDS (any tiles past it are
// left off the list, and keep the default order).
#define MAX_ROWS TILE_ORDER_MAX_IDS

// This screen's root object, or NULL when it isn't showing.
static lv_obj_t *s_screen = NULL;
// The screen to return to on Back (the Settings screen), recorded by
// tile_order_screen_show().
static lv_obj_t *s_previous_screen = NULL;
// The scrolling container the rows live in; child of s_screen.
static lv_obj_t *s_list = NULL;
// The header's Reset button — disabled while no custom order is saved.
static lv_obj_t *s_reset_btn = NULL;

// One row's widgets: the tile's title label, its show/hide (eye) button
// and that button's glyph label, and its ▲/▼ buttons.
typedef struct {
    lv_obj_t *label;
    lv_obj_t *eye_btn;
    lv_obj_t *eye_label;
    lv_obj_t *up_btn;
    lv_obj_t *down_btn;
} row_t;

// The rows currently built in s_list: s_rows[0 .. s_row_count-1], in
// display order. s_row_count is in [0, MAX_ROWS], or ROWS_NOT_BUILT before
// the first sync_rows() on a newly shown screen.
#define ROWS_NOT_BUILT ((size_t)-1)
static row_t s_rows[MAX_ROWS];
static size_t s_row_count = 0;

static void move_btn_cb(lv_event_t *e);
static void eye_btn_cb(lv_event_t *e);

// Enables or disables a button (LV_STATE_DISABLED greys it out and stops
// it taking clicks).
// btn: the button; must not be NULL.
// enabled: true to enable, false to disable.
// Returns: nothing (void).
static void set_enabled(lv_obj_t *btn, bool enabled)
{
    if (enabled) {
        lv_obj_clear_state(btn, LV_STATE_DISABLED);
    } else {
        lv_obj_add_state(btn, LV_STATE_DISABLED);
    }
}

// Creates one row's ▲ or ▼ button.
// parent: the row container; must not be NULL.
// symbol: the button's glyph (LV_SYMBOL_UP or LV_SYMBOL_DOWN); must not be
// NULL.
// row: the row's 0-based index, carried in the button's user data.
// offset: -1 (move up) or +1 (move down), carried in the event's user data.
// Returns: the new button.
static lv_obj_t *create_move_button(lv_obj_t *parent, const char *symbol, size_t row, intptr_t offset)
{
    lv_obj_t *btn = lv_btn_create(parent);
    lv_obj_set_size(btn, 56, 40); // big enough to hit reliably with a finger
    lv_obj_set_user_data(btn, (void *)(uintptr_t)row);
    lv_obj_add_event_cb(btn, move_btn_cb, LV_EVENT_CLICKED, (void *)offset);
    lv_obj_t *label = lv_label_create(btn);
    lv_label_set_text(label, symbol);
    lv_obj_center(label);
    return btn;
}

// Brings the list up to date with the dashboard's current tile order:
// rebuilds the rows if the number of tiles changed (e.g. a refresh added
// or dropped a tile while this screen was open), otherwise just rewrites
// each row's title in place — so the list keeps its scroll position as
// tiles are moved. Also refreshes which ▲/▼ buttons and Reset are enabled.
// Takes no arguments. Returns: nothing (void).
static void sync_rows(void)
{
    size_t count = dashboard_tileview_tile_count();
    if (count > MAX_ROWS) {
        count = MAX_ROWS;
    }

    if (count != s_row_count) {
        lv_obj_clean(s_list);
        if (count == 0) {
            lv_obj_t *empty = lv_label_create(s_list);
            lv_obj_set_width(empty, lv_pct(100));
            lv_label_set_long_mode(empty, LV_LABEL_LONG_WRAP);
            lv_label_set_text(empty, tr("The dashboard's tiles will appear here once its readings have loaded."));
        }
        for (size_t i = 0; i < count; i++) {
            lv_obj_t *row = lv_obj_create(s_list);
            lv_obj_set_size(row, lv_pct(100), LV_SIZE_CONTENT);
            lv_obj_set_style_pad_all(row, 6, 0);
            lv_obj_set_flex_flow(row, LV_FLEX_FLOW_ROW);
            lv_obj_set_flex_align(row, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
            lv_obj_clear_flag(row, LV_OBJ_FLAG_SCROLLABLE);

            s_rows[i].label = lv_label_create(row);
            lv_obj_set_flex_grow(s_rows[i].label, 1);
            lv_label_set_long_mode(s_rows[i].label, LV_LABEL_LONG_DOT);
            lv_obj_set_style_text_font(s_rows[i].label, &sensecap_latin_14, 0);

            // Show/hide: an open eye while the tile is shown, a closed one
            // while it's hidden (the title is dimmed then, too).
            s_rows[i].eye_btn = lv_btn_create(row);
            lv_obj_set_size(s_rows[i].eye_btn, 56, 40);
            lv_obj_set_user_data(s_rows[i].eye_btn, (void *)(uintptr_t)i);
            lv_obj_add_event_cb(s_rows[i].eye_btn, eye_btn_cb, LV_EVENT_CLICKED, NULL);
            s_rows[i].eye_label = lv_label_create(s_rows[i].eye_btn);
            lv_obj_center(s_rows[i].eye_label);
            s_rows[i].up_btn = create_move_button(row, LV_SYMBOL_UP, i, -1);
            s_rows[i].down_btn = create_move_button(row, LV_SYMBOL_DOWN, i, +1);
        }
        s_row_count = count;
    }

    for (size_t i = 0; i < s_row_count; i++) {
        const char *title = dashboard_tileview_tile_title(i);
        lv_label_set_text(s_rows[i].label, title != NULL ? title : "");
        bool hidden = dashboard_tileview_tile_hidden(i);
        lv_obj_set_style_text_opa(s_rows[i].label, hidden ? LV_OPA_50 : LV_OPA_COVER, 0);
        lv_label_set_text(s_rows[i].eye_label, hidden ? LV_SYMBOL_EYE_CLOSE : LV_SYMBOL_EYE_OPEN);
        set_enabled(s_rows[i].up_btn, i > 0);
        set_enabled(s_rows[i].down_btn, i + 1 < s_row_count);
    }
    set_enabled(s_reset_btn, tile_order_has_custom() || tile_order_has_hidden());
}

// LV_EVENT_CLICKED handler for a row's ▲/▼ button: swaps that tile with
// its neighbor, saves the new order, rebuilds the dashboard in it, and
// refreshes the list.
// e: the click event; its target's user data is the row index, and the
// event's user data is the offset (-1 up, +1 down). Must not be NULL.
// Returns: nothing (void).
static void move_btn_cb(lv_event_t *e)
{
    size_t row = (size_t)(uintptr_t)lv_obj_get_user_data(lv_event_get_target(e));
    intptr_t offset = (intptr_t)lv_event_get_user_data(e);
    size_t count = dashboard_tileview_tile_count();
    if (count > MAX_ROWS) {
        count = MAX_ROWS;
    }
    long target = (long)row + (long)offset;
    if (row >= count || target < 0 || target >= (long)count) {
        return; // defensive — the button would have been disabled
    }

    // Copies of the IDs in their new order: the dashboard owns the
    // originals, and rebuilding it below frees them.
    static char ids[MAX_ROWS][SENSECAP_MEASUREMENT_ID_MAX];
    const char *id_ptrs[MAX_ROWS];
    for (size_t i = 0; i < count; i++) {
        const char *id = dashboard_tileview_tile_id(i);
        strncpy(ids[i], id != NULL ? id : "", sizeof(ids[i]) - 1);
        ids[i][sizeof(ids[i]) - 1] = '\0';
        id_ptrs[i] = ids[i];
    }
    const char *moved = id_ptrs[row];
    id_ptrs[row] = id_ptrs[target];
    id_ptrs[target] = moved;

    tile_order_save_displayed(id_ptrs, count);
    dashboard_tileview_refresh_display();
    sync_rows();
}

// LV_EVENT_CLICKED handler for a row's eye button: switches that tile
// off (or back on), saves it, rebuilds the dashboard without (or with) it,
// and refreshes the list. The row stays where it is either way.
// e: the click event; its target's user data is the row index. Must not
// be NULL.
// Returns: nothing (void).
static void eye_btn_cb(lv_event_t *e)
{
    size_t row = (size_t)(uintptr_t)lv_obj_get_user_data(lv_event_get_target(e));
    const char *id = dashboard_tileview_tile_id(row);
    if (id == NULL) {
        return; // defensive — the list is rebuilt whenever the tiles change
    }
    // Copied: rebuilding the dashboard below frees the original.
    char id_copy[SENSECAP_MEASUREMENT_ID_MAX];
    strncpy(id_copy, id, sizeof(id_copy) - 1);
    id_copy[sizeof(id_copy) - 1] = '\0';
    tile_order_set_hidden(id_copy, !dashboard_tileview_tile_hidden(row));
    dashboard_tileview_refresh_display();
    sync_rows();
}

// LV_EVENT_CLICKED handler for Reset: clears the saved order and the
// hidden tiles, rebuilds the dashboard in the default order with every
// tile shown, and refreshes the list.
// e: the click event; unused.
// Returns: nothing (void).
static void reset_btn_cb(lv_event_t *e)
{
    (void)e;
    tile_order_reset();
    dashboard_tileview_refresh_display();
    sync_rows();
}

// LV_EVENT_CLICKED handler for Back: returns to the Settings screen and
// deletes this one — the same pattern as ui/settings_screen.c's own
// back_btn_cb().
// e: the click event; unused.
// Returns: nothing (void).
static void back_btn_cb(lv_event_t *e)
{
    (void)e;
    if (s_previous_screen != NULL) {
        lv_scr_load(s_previous_screen);
    }
    lv_obj_t *to_delete = s_screen;
    s_screen = NULL;
    s_list = NULL;
    s_reset_btn = NULL;
    s_row_count = 0;
    lv_obj_del_async(to_delete); // deferred: we may still be mid-event-dispatch
}

// See tile_order_screen.h for this function's full contract.
void tile_order_screen_show(void)
{
    s_previous_screen = lv_scr_act();

    s_screen = lv_obj_create(NULL);
    lv_obj_set_flex_flow(s_screen, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(s_screen, 8, 0);
    lv_obj_clear_flag(s_screen, LV_OBJ_FLAG_SCROLLABLE); // only the list scrolls

    lv_obj_t *header = lv_obj_create(s_screen);
    lv_obj_set_size(header, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(header, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(header, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_clear_flag(header, LV_OBJ_FLAG_SCROLLABLE);

    lv_obj_t *back_btn = lv_btn_create(header);
    lv_obj_add_event_cb(back_btn, back_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_label_set_text_fmt(lv_label_create(back_btn), LV_SYMBOL_LEFT " %s", tr("Back"));

    lv_label_set_text(lv_label_create(header), tr("Tile Order"));

    s_reset_btn = lv_btn_create(header);
    lv_obj_add_event_cb(s_reset_btn, reset_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_label_set_text(lv_label_create(s_reset_btn), tr("Reset"));

    s_list = lv_obj_create(s_screen);
    lv_obj_set_width(s_list, lv_pct(100));
    lv_obj_set_flex_grow(s_list, 1);
    lv_obj_set_flex_flow(s_list, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(s_list, 4, 0);

    s_row_count = ROWS_NOT_BUILT; // forces sync_rows() to build the list (or its empty message)
    sync_rows();

    lv_scr_load(s_screen);
}
