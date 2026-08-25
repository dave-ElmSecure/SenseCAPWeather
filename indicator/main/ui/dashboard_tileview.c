#include "dashboard_tileview.h"

#include <string.h>
#include "tile.h"
#include "history_chart.h"
#include "../format/measurement.h"

// The card created by tile_create()/tile_create_air_quality() is itself a
// separate clickable object sitting on top of the tileview page (LVGL
// hit-tests to the deepest clickable object under a touch point, so a tap
// that lands on the card's own visible content — the normal case, since
// it's what's actually drawn — never reaches a handler registered on the
// page itself; only taps landing in the page's margin *around* the card
// would). This is that real bug's fix: attach directly to the card, which
// is what an intentional tap almost always actually hits.
static void tile_card_click_cb(lv_event_t *e)
{
    lv_obj_t *card = lv_event_get_target(e);
    history_chart_show(tile_measurement_id(card));
}

// Kept in addition to tile_card_click_cb() above (not instead of) purely
// as a larger, more forgiving hit target: a tap landing in the page's own
// margin around the card (it's sized to 90%/60% of the page, not the
// full page — see tile.c's create_container()) still opens the chart too,
// rather than doing nothing.
static void tile_page_click_cb(lv_event_t *e)
{
    lv_obj_t *page = lv_event_get_target(e);
    lv_obj_t *card = lv_obj_get_child(page, 0);
    if (card != NULL) {
        history_chart_show(tile_measurement_id(card));
    }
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

    int column = 0;
    for (size_t i = 0; i < count; i++, column++) {
        lv_obj_t *page = lv_tileview_add_tile(tileview, column, 0, LV_DIR_HOR);
        lv_obj_t *card = tile_create(page, &readings[order[i]]);
        lv_obj_add_event_cb(card, tile_card_click_cb, LV_EVENT_CLICKED, NULL);
        lv_obj_add_event_cb(page, tile_page_click_cb, LV_EVENT_CLICKED, NULL);
    }

    if (has_air_quality) {
        lv_obj_t *page = lv_tileview_add_tile(tileview, column, 0, LV_DIR_HOR);
        lv_obj_t *card = tile_create_air_quality(page, air_quality);
        lv_obj_add_event_cb(card, tile_card_click_cb, LV_EVENT_CLICKED, NULL);
        lv_obj_add_event_cb(page, tile_page_click_cb, LV_EVENT_CLICKED, NULL);
    }
}
