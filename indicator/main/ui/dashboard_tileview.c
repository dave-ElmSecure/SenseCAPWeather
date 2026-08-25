#include "dashboard_tileview.h"

#include <string.h>
#include "tile.h"
#include "history_chart.h"
#include "../format/measurement.h"

// 3x3 grid of tiles per screen, swipe left/right (LV_DIR_HOR, same as the
// old one-tile-per-page layout) between pages of 9. Requested directly:
// "Organize the display such that 9 tiles are visible on each screen
// (3x3) and a swipe left shows the other tiles."
#define GRID_COLS 3
#define GRID_ROWS 3
#define TILES_PER_PAGE (GRID_COLS * GRID_ROWS)

// LVGL keeps a pointer to these (lv_obj_set_grid_dsc_array() doesn't
// copy them), so they must outlive every page — file-scope static, not
// stack-local. Three equal-fraction columns/rows exactly fill each page
// regardless of its pixel size.
static const lv_coord_t GRID_COL_DSC[] = {LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_TEMPLATE_LAST};
static const lv_coord_t GRID_ROW_DSC[] = {LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_TEMPLATE_LAST};

// The card created by tile_create()/tile_create_air_quality() is itself a
// separate clickable object sitting on top of its grid cell (LVGL
// hit-tests to the deepest clickable object under a touch point, so a tap
// landing on the card's own visible content — the normal case — is what
// this needs to handle directly, not a handler on some ancestor).
static void tile_card_click_cb(lv_event_t *e)
{
    lv_obj_t *card = lv_event_get_target(e);
    history_chart_show(tile_measurement_id(card));
}

// One new page (tileview column), laid out as a 3x3 grid ready to receive
// up to TILES_PER_PAGE cards via place_in_grid() below.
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
static void place_in_grid(lv_obj_t *card, int slot)
{
    int col = slot % GRID_COLS;
    int row = slot / GRID_COLS;
    lv_obj_set_grid_cell(card, LV_GRID_ALIGN_STRETCH, col, 1, LV_GRID_ALIGN_STRETCH, row, 1);
}

lv_obj_t *dashboard_tileview_create(void)
{
    return lv_tileview_create(NULL);
}

void dashboard_tileview_update(lv_obj_t *tileview, const sensecap_reading_t *readings, size_t reading_count,
                                const air_quality_reading_t *air_quality, bool has_air_quality)
{
    lv_obj_clean(tileview);

    // Sort indices by tile display order (measurement_priority_rank) —
    // insertion sort is plenty for the handful of channels a real device
    // reports, and avoids depending on qsort_r (not consistently
    // available across newlib configs) for a context-carrying comparator.
    size_t order[64];
    size_t count = reading_count < 64 ? reading_count : 64;
    for (size_t i = 0; i < count; i++) {
        order[i] = i;
    }
    for (size_t i = 1; i < count; i++) {
        size_t key = order[i];
        int key_rank = measurement_priority_rank(readings[key].measurement_id);
        size_t j = i;
        while (j > 0 && measurement_priority_rank(readings[order[j - 1]].measurement_id) > key_rank) {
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
            page = create_grid_page(tileview, column++);
        }
        lv_obj_t *card = tile_create(page, &readings[order[i]]);
        lv_obj_add_event_cb(card, tile_card_click_cb, LV_EVENT_CLICKED, NULL);
        place_in_grid(card, slot_in_page);
        slot_in_page = (slot_in_page + 1) % TILES_PER_PAGE;
    }

    if (has_air_quality) {
        if (slot_in_page == 0) {
            page = create_grid_page(tileview, column++);
        }
        lv_obj_t *card = tile_create_air_quality(page, air_quality);
        lv_obj_add_event_cb(card, tile_card_click_cb, LV_EVENT_CLICKED, NULL);
        place_in_grid(card, slot_in_page);
    }
}
