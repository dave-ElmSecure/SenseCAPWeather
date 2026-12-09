#include "provisioning_choice_screen.h"

#include "lvgl.h"
#include "format/i18n.h"
#include "fonts/sensecap_fonts.h"

// The callback passed to the current/most-recent
// provisioning_choice_screen_show() call for "Pair with Phone", or NULL
// if the screen has never been shown. Invoked once from pair_btn_cb().
static provisioning_choice_pair_cb_t s_on_pair = NULL;
// Same as s_on_pair, for "Enter Manually" / manual_btn_cb().
static provisioning_choice_manual_cb_t s_on_manual = NULL;

// LV_EVENT_CLICKED handler for the "Pair with Phone" button — disables
// the button and relabels it before calling s_on_pair(), so a repeat tap
// while BLE provisioning is already advertising is silently ignored
// instead of reaching net/provisioning.h's provisioning_start_ble() a
// second time. Reproduced on hardware, not a hypothetical: a second call
// while already advertising gets rejected by `wifi_provisioning` itself
// (`ESP_ERR_INVALID_STATE`, logged as "Provisioning manager already
// initialized") — harmless, but confusing, since this screen previously
// gave no visual indication that the first tap had already done
// anything, making a second tap a natural thing to try.
// e: the LVGL click event; its target is the tapped button (this
// screen's pair_btn — the only button this handler is ever attached to).
// Must not be NULL.
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void pair_btn_cb(lv_event_t *e)
{
    lv_obj_t *btn = lv_event_get_target(e);
    if (lv_obj_has_state(btn, LV_STATE_DISABLED)) {
        return;
    }
    lv_obj_add_state(btn, LV_STATE_DISABLED);
    lv_obj_t *label = lv_obj_get_child(btn, 0);
    if (label != NULL) {
        lv_label_set_text_fmt(label, LV_SYMBOL_BLUETOOTH "  %s", tr("Advertising\xE2\x80\xA6"));
    }
    if (s_on_pair != NULL) {
        s_on_pair();
    }
}

// LV_EVENT_CLICKED handler for the "Enter Manually" button.
// e: the LVGL click event; unused.
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void manual_btn_cb(lv_event_t *e)
{
    (void)e;
    if (s_on_manual != NULL) {
        s_on_manual();
    }
}

// See provisioning_choice_screen.h for this function's full contract.
void provisioning_choice_screen_show(provisioning_choice_pair_cb_t on_pair, provisioning_choice_manual_cb_t on_manual)
{
    s_on_pair = on_pair;
    s_on_manual = on_manual;

    lv_obj_t *screen = lv_obj_create(NULL);
    lv_obj_set_flex_flow(screen, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(screen, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_row(screen, 16, 0);

    lv_obj_t *title = lv_label_create(screen);
    lv_label_set_text(title, tr("Set Up SenseCAP Indicator"));
    lv_obj_set_style_text_font(title, &sensecap_latin_24, 0);

    lv_obj_t *subtitle = lv_label_create(screen);
    lv_label_set_text(subtitle, tr("Choose how to set up Wi-Fi and your SenseCAP station"));
    lv_obj_set_style_text_font(subtitle, &sensecap_latin_14, 0);
    lv_obj_set_width(subtitle, lv_pct(80));
    lv_label_set_long_mode(subtitle, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_align(subtitle, LV_TEXT_ALIGN_CENTER, 0);

    lv_obj_t *pair_btn = lv_btn_create(screen);
    lv_obj_set_size(pair_btn, 280, 60);
    lv_obj_add_event_cb(pair_btn, pair_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_obj_t *pair_label = lv_label_create(pair_btn);
    lv_label_set_text_fmt(pair_label, LV_SYMBOL_BLUETOOTH "  %s", tr("Pair with Phone"));
    lv_obj_center(pair_label);

    lv_obj_t *manual_btn = lv_btn_create(screen);
    lv_obj_set_size(manual_btn, 280, 60);
    lv_obj_add_event_cb(manual_btn, manual_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_obj_t *manual_label = lv_label_create(manual_btn);
    lv_label_set_text_fmt(manual_label, LV_SYMBOL_EDIT "  %s", tr("Enter Manually"));
    lv_obj_center(manual_label);

    lv_scr_load(screen);
}
