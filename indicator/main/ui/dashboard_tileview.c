#include "dashboard_tileview.h"

#include <string.h>
#include "tile.h"
#include "history_chart.h"
#include "../format/measurement.h"

// A tileview page's only child is the tile card created by tile_create()/
// tile_create_air_quality() — clicking anywhere on the page (LVGL
// distinguishes a tap from a swipe-to-scroll itself) opens that tile's
// history chart, mirroring DashboardView.swift's onTapGesture per tile.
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
        tile_create(page, &readings[order[i]]);
        lv_obj_add_event_cb(page, tile_page_click_cb, LV_EVENT_CLICKED, NULL);
    }

    if (has_air_quality) {
        lv_obj_t *page = lv_tileview_add_tile(tileview, column, 0, LV_DIR_HOR);
        tile_create_air_quality(page, air_quality);
        lv_obj_add_event_cb(page, tile_page_click_cb, LV_EVENT_CLICKED, NULL);
    }
}
