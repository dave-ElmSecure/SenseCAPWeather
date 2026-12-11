#include "settings_screen.h"

#include "lvgl.h"
#include "dashboard_tileview.h"
#include "idle_screen.h"
#include "tile_order_screen.h"
#include "../board/display_init.h"
#include "../storage/theme_store.h"
#include "../storage/screen_timeout_store.h"
#include "../storage/brightness_store.h"
#include "night_dim.h"
#include "../format/unit_preferences.h"
#include "format/i18n.h"
#include "fonts/sensecap_fonts.h"

// The two Appearance options, in the fixed order their buttons are
// created in — index i's button corresponds to kAppearanceValues[i]/
// kAppearanceLabels[i]. Light first since it's this app's own default
// (matches its original, pre-this-feature appearance) — same
// "declaration order, not alphabetical" reasoning as kTemperatureValues
// below (there's no scrolling list here to alphabetize for).
static const app_theme_t kAppearanceValues[] = {APP_THEME_LIGHT, APP_THEME_DARK};
static const char *kAppearanceLabels[] = {"Light", "Dark"};
// Number of Appearance options — always 2 (recomputed at compile time
// via sizeof). Must match kAppearanceValues/kAppearanceLabels's length
// and s_appearance_buttons's capacity.
#define APPEARANCE_OPTION_COUNT (sizeof(kAppearanceValues) / sizeof(kAppearanceValues[0]))

// The two Temperature options, in the fixed order their buttons are
// created in — index i's button corresponds to kTemperatureValues[i]/
// kTemperatureLabels[i]. Declaration order (Celsius before Fahrenheit),
// not alphabetical — unlike iOS's Picker (see
// LabeledUnit.allCasesSortedByLabel in UnitPreferences.swift), this
// screen shows every option as a single row of buttons rather than a
// scrolling list, so alphabetizing buys no browsing convenience and a
// fixed logical order (raw SenseCAP unit first, then its conversions) is
// clearer.
static const unit_temperature_t kTemperatureValues[] = {UNIT_TEMPERATURE_CELSIUS, UNIT_TEMPERATURE_FAHRENHEIT};
static const char *kTemperatureLabels[] = {"\xC2\xB0" "C", "\xC2\xB0" "F"};
// Number of Temperature options — always 2 (recomputed at compile time
// via sizeof). Must match kTemperatureValues/kTemperatureLabels's length
// and s_temperature_buttons's capacity.
#define TEMPERATURE_OPTION_COUNT (sizeof(kTemperatureValues) / sizeof(kTemperatureValues[0]))

// The three Pressure options — see kTemperatureValues's doc comment for
// the ordering rationale (inHg first since it's this app's own default,
// not because of any alphabetical rule).
static const unit_pressure_t kPressureValues[] = {UNIT_PRESSURE_INHG, UNIT_PRESSURE_MMHG, UNIT_PRESSURE_HPA};
static const char *kPressureLabels[] = {"inHg", "mmHg", "hPa"};
// Number of Pressure options — always 3 (recomputed at compile time via
// sizeof). Must match kPressureValues/kPressureLabels's length and
// s_pressure_buttons's capacity.
#define PRESSURE_OPTION_COUNT (sizeof(kPressureValues) / sizeof(kPressureValues[0]))

// The five Wind Speed options — see kTemperatureValues's doc comment for
// the ordering rationale (m/s first as SenseCAP's own raw unit).
static const unit_speed_t kSpeedValues[] = {UNIT_SPEED_MPS, UNIT_SPEED_KNOTS, UNIT_SPEED_MPH, UNIT_SPEED_KPH,
                                             UNIT_SPEED_SMOOTS_PER_FORTNIGHT};
static const char *kSpeedLabels[] = {"m/s", "kn", "mph", "km/h", "s/f"};
// Number of Wind Speed options — always 5 (recomputed at compile time via
// sizeof). Must match kSpeedValues/kSpeedLabels's length and
// s_speed_buttons's capacity.
#define SPEED_OPTION_COUNT (sizeof(kSpeedValues) / sizeof(kSpeedValues[0]))

// The five Screen Timeout options, in the fixed order requested (short
// durations first, Off last) — see kTemperatureValues's doc comment for
// why declaration order rather than alphabetical; here it's also simply
// the order the feature was requested in: "10s,30s,1min,10min,off."
static const screen_timeout_t kScreenTimeoutValues[] = {SCREEN_TIMEOUT_10S, SCREEN_TIMEOUT_30S, SCREEN_TIMEOUT_1MIN,
                                                          SCREEN_TIMEOUT_10MIN, SCREEN_TIMEOUT_OFF};
static const char *kScreenTimeoutLabels[] = {"10s", "30s", "1 min", "10 min", "Off"};
// Number of Screen Timeout options — always 5 (recomputed at compile
// time via sizeof). Must match kScreenTimeoutValues/kScreenTimeoutLabels's
// length and s_screen_timeout_buttons's capacity.
#define SCREEN_TIMEOUT_OPTION_COUNT (sizeof(kScreenTimeoutValues) / sizeof(kScreenTimeoutValues[0]))

// The four Brightness options (see storage/brightness_store.h), dimmest
// first.
static const brightness_level_t kBrightnessValues[] = {BRIGHTNESS_25, BRIGHTNESS_50, BRIGHTNESS_75, BRIGHTNESS_100};
static const char *kBrightnessLabels[] = {"25%", "50%", "75%", "100%"};
// Number of Brightness options — always 4. Must match the arrays above
// and s_brightness_buttons's capacity.
#define BRIGHTNESS_OPTION_COUNT (sizeof(kBrightnessValues) / sizeof(kBrightnessValues[0]))

// The Night Dimming options (see ui/night_dim.h): Off, then the three
// night windows, earliest first.
static const night_dim_t kNightDimValues[] = {NIGHT_DIM_OFF, NIGHT_DIM_9PM_6AM, NIGHT_DIM_10PM_7AM, NIGHT_DIM_11PM_7AM};
static const char *kNightDimLabels[] = {"Off", "9p-6a", "10p-7a", "11p-7a"};
// Number of Night Dimming options — always 4. Must match the arrays above
// and s_night_dim_buttons's capacity.
#define NIGHT_DIM_OPTION_COUNT (sizeof(kNightDimValues) / sizeof(kNightDimValues[0]))

// The currently-shown full-screen settings object, or NULL when no
// settings screen is currently displayed/being built. Created in
// settings_screen_show(), deleted (asynchronously) in back_btn_cb().
static lv_obj_t *s_screen = NULL;
// The screen that was active before settings_screen_show() was called
// (always the dashboard root — this screen is only ever opened from
// there, via dashboard_tileview.c's settings button) — back_btn_cb()
// reloads this on Back.
static lv_obj_t *s_previous_screen = NULL;

// The option buttons for each category, in the same order as their
// corresponding kXValues/kXLabels arrays — used both to restyle the
// selected one (LV_STATE_CHECKED) and, via linear search on tap, to map
// a clicked button back to its index into kXValues. Populated in
// settings_screen_show(); stale (pointing at deleted objects) once
// back_btn_cb() has torn down s_screen, but never read after that point.
static lv_obj_t *s_appearance_buttons[APPEARANCE_OPTION_COUNT];
static lv_obj_t *s_temperature_buttons[TEMPERATURE_OPTION_COUNT];
static lv_obj_t *s_pressure_buttons[PRESSURE_OPTION_COUNT];
static lv_obj_t *s_speed_buttons[SPEED_OPTION_COUNT];
static lv_obj_t *s_screen_timeout_buttons[SCREEN_TIMEOUT_OPTION_COUNT];
static lv_obj_t *s_brightness_buttons[BRIGHTNESS_OPTION_COUNT];
static lv_obj_t *s_night_dim_buttons[NIGHT_DIM_OPTION_COUNT];

// Marks exactly one button in a category as selected (LV_STATE_CHECKED
// — rendered with an explicit solid-blue background and white text, set
// per-button in add_category() below, not just left to whatever the
// default LVGL theme does with that state on its own; see that
// function's own doc comment for why this needed to be explicit),
// clearing that state on every other button in the same category —
// implements single-selection ("radio button") behavior
// without LVGL's LV_OBJ_FLAG_CHECKABLE auto-toggle (this function's own
// unconditional add/clear on every call makes the end state correct
// regardless of whatever toggle behavior, if any, ran before it).
// buttons: array of this category's option buttons; must not be NULL,
// and every element must be a valid, non-deleted lv_obj_t*.
// count: number of valid entries in `buttons`. Valid range: > 0 (every
// call site passes one of the fixed *_OPTION_COUNT constants above).
// selected_index: which button to mark selected. Valid range:
// [0, count - 1].
// Returns: nothing (void).
static void select_button(lv_obj_t **buttons, size_t count, size_t selected_index)
{
    for (size_t i = 0; i < count; i++) {
        if (i == selected_index) {
            lv_obj_add_state(buttons[i], LV_STATE_CHECKED);
        } else {
            lv_obj_clear_state(buttons[i], LV_STATE_CHECKED);
        }
    }
}

// Finds the index of `target` within `buttons`, for mapping a click
// event's target object back to "which option was this."
// buttons: array to search; must not be NULL.
// count: number of valid entries in `buttons`. Valid range: > 0.
// target: the lv_obj_t* to search for (typically from
// lv_event_get_target()); must not be NULL.
// Returns: the index in [0, count - 1] where buttons[index] == target,
// or -1 if `target` isn't in `buttons` at all (shouldn't happen for any
// event this file's own click handlers receive, since they're only ever
// attached to buttons that were also stored in one of these arrays).
static int find_button_index(lv_obj_t **buttons, size_t count, lv_obj_t *target)
{
    for (size_t i = 0; i < count; i++) {
        if (buttons[i] == target) {
            return (int)i;
        }
    }
    return -1;
}

// LV_EVENT_CLICKED handler for one Appearance option button — applies
// the tapped theme immediately (display_set_theme() restyles every
// object already on screen, including this settings screen itself, not
// just future ones — see its own doc comment) and persists it, so unlike
// the Temperature/Pressure/Wind Speed handlers below there's no need to
// wait for Back to see the effect.
// e: the LVGL click event; its target is the tapped button. Must not be
// NULL, and its target must be one of s_appearance_buttons (always true
// for events reaching this handler).
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void appearance_btn_cb(lv_event_t *e)
{
    int index = find_button_index(s_appearance_buttons, APPEARANCE_OPTION_COUNT, lv_event_get_target(e));
    if (index < 0) {
        return; // defensive — see find_button_index()'s doc comment
    }
    select_button(s_appearance_buttons, APPEARANCE_OPTION_COUNT, (size_t)index);

    app_theme_t theme = kAppearanceValues[index];
    display_set_theme(theme);
    theme_store_save(theme);
}

// LV_EVENT_CLICKED handler for one Temperature option button — applies
// and persists the tapped option, then redraws the (currently hidden,
// behind this screen) dashboard so it reflects the change as soon as the
// user taps Back.
// e: the LVGL click event; its target is the tapped button. Must not be
// NULL, and its target must be one of s_temperature_buttons (always true
// for events reaching this handler).
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void temperature_btn_cb(lv_event_t *e)
{
    int index = find_button_index(s_temperature_buttons, TEMPERATURE_OPTION_COUNT, lv_event_get_target(e));
    if (index < 0) {
        return; // defensive — see find_button_index()'s doc comment
    }
    select_button(s_temperature_buttons, TEMPERATURE_OPTION_COUNT, (size_t)index);

    unit_preferences_t prefs = unit_preferences_get();
    prefs.temperature = kTemperatureValues[index];
    unit_preferences_set(&prefs);
    dashboard_tileview_refresh_display();
}

// LV_EVENT_CLICKED handler for one Pressure option button — see
// temperature_btn_cb()'s doc comment for the full behavior; identical
// except for which category/array it acts on.
static void pressure_btn_cb(lv_event_t *e)
{
    int index = find_button_index(s_pressure_buttons, PRESSURE_OPTION_COUNT, lv_event_get_target(e));
    if (index < 0) {
        return;
    }
    select_button(s_pressure_buttons, PRESSURE_OPTION_COUNT, (size_t)index);

    unit_preferences_t prefs = unit_preferences_get();
    prefs.pressure = kPressureValues[index];
    unit_preferences_set(&prefs);
    dashboard_tileview_refresh_display();
}

// LV_EVENT_CLICKED handler for one Wind Speed option button — see
// temperature_btn_cb()'s doc comment for the full behavior; identical
// except for which category/array it acts on.
static void speed_btn_cb(lv_event_t *e)
{
    int index = find_button_index(s_speed_buttons, SPEED_OPTION_COUNT, lv_event_get_target(e));
    if (index < 0) {
        return;
    }
    select_button(s_speed_buttons, SPEED_OPTION_COUNT, (size_t)index);

    unit_preferences_t prefs = unit_preferences_get();
    prefs.speed = kSpeedValues[index];
    unit_preferences_set(&prefs);
    dashboard_tileview_refresh_display();
}

// LV_EVENT_CLICKED handler for one Screen Timeout option button —
// applies the tapped timeout immediately (idle_screen_set_timeout()
// takes effect on the inactivity timer's very next poll tick — see its
// own doc comment, including what happens if Off is picked while
// already idle) and persists it, same "no need to wait for Back"
// reasoning as appearance_btn_cb() above (unlike the
// Temperature/Pressure/Wind Speed rows, whose effect is only visible on
// the dashboard behind this screen).
// e: the LVGL click event; its target is the tapped button. Must not be
// NULL, and its target must be one of s_screen_timeout_buttons (always
// true for events reaching this handler).
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void screen_timeout_btn_cb(lv_event_t *e)
{
    int index = find_button_index(s_screen_timeout_buttons, SCREEN_TIMEOUT_OPTION_COUNT, lv_event_get_target(e));
    if (index < 0) {
        return; // defensive — see find_button_index()'s doc comment
    }
    select_button(s_screen_timeout_buttons, SCREEN_TIMEOUT_OPTION_COUNT, (size_t)index);

    screen_timeout_t timeout = kScreenTimeoutValues[index];
    idle_screen_set_timeout(timeout);
    screen_timeout_store_save(timeout);
}

// LV_EVENT_CLICKED handler for the Brightness buttons — applies the
// tapped level at once (ui/night_dim.h) and saves it.
// e: the click event; its target is one of s_brightness_buttons. Must not
// be NULL.
// Returns: nothing (void).
static void brightness_btn_cb(lv_event_t *e)
{
    int index = find_button_index(s_brightness_buttons, BRIGHTNESS_OPTION_COUNT, lv_event_get_target(e));
    if (index < 0) {
        return;
    }
    select_button(s_brightness_buttons, BRIGHTNESS_OPTION_COUNT, (size_t)index);
    night_dim_set_brightness(kBrightnessValues[index]);
    brightness_store_save_level(kBrightnessValues[index]);
}

// LV_EVENT_CLICKED handler for the Night Dimming buttons — applies the
// tapped schedule at once (ui/night_dim.h) and saves it.
// e: the click event; its target is one of s_night_dim_buttons. Must not
// be NULL.
// Returns: nothing (void).
static void night_dim_btn_cb(lv_event_t *e)
{
    int index = find_button_index(s_night_dim_buttons, NIGHT_DIM_OPTION_COUNT, lv_event_get_target(e));
    if (index < 0) {
        return;
    }
    select_button(s_night_dim_buttons, NIGHT_DIM_OPTION_COUNT, (size_t)index);
    night_dim_set_schedule(kNightDimValues[index]);
    brightness_store_save_night(kNightDimValues[index]);
}

// LV_EVENT_CLICKED handler for the settings screen's "Back" button —
// returns to the dashboard and deletes this screen. Structurally
// identical to history_chart.c's own back_btn_cb() (this app's standard
// pattern for a full-screen page reached from, and returning to, the
// dashboard).
// e: the LVGL click event; unused.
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
    lv_obj_del_async(to_delete); // deferred: the screen we're deleting may still be mid-event-dispatch
}

// LV_EVENT_CLICKED handler for the "Tile Order" button — opens
// ui/tile_order_screen.h's page, which returns here on its own Back.
// e: the click event; unused.
// Returns: nothing (void) — matches lv_obj_add_event_cb()'s callback
// signature.
static void tile_order_btn_cb(lv_event_t *e)
{
    (void)e;
    tile_order_screen_show();
}

// Creates one category's label + row of option buttons.
// parent: the container these become children of; must not be NULL.
// category_label: NUL-terminated section title (e.g. "Temperature");
// must not be NULL.
// option_labels: array of NUL-terminated button labels; must not be
// NULL, and must have at least `option_count` entries.
// option_count: number of options/buttons to create. Valid range: > 0.
// buttons_out: caller-owned array this function fills with the created
// button objects, in the same order as option_labels; must not be NULL,
// and must have room for at least `option_count` entries.
// click_cb: event callback to attach to every created button for
// LV_EVENT_CLICKED; must not be NULL.
// Returns: nothing (void).
static void add_category(lv_obj_t *parent, const char *category_label, const char **option_labels,
                          size_t option_count, lv_obj_t **buttons_out, lv_event_cb_t click_cb)
{
    lv_obj_t *section = lv_obj_create(parent);
    lv_obj_set_size(section, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_style_border_width(section, 0, 0);
    lv_obj_set_flex_flow(section, LV_FLEX_FLOW_COLUMN);

    lv_obj_t *label = lv_label_create(section);
    lv_label_set_text(label, tr(category_label));
    lv_obj_set_style_text_font(label, &sensecap_latin_14, 0);

    lv_obj_t *btn_row = lv_obj_create(section);
    lv_obj_set_size(btn_row, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_style_border_width(btn_row, 0, 0);
    lv_obj_set_flex_flow(btn_row, LV_FLEX_FLOW_ROW_WRAP);
    lv_obj_set_flex_align(btn_row, LV_FLEX_ALIGN_SPACE_EVENLY, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);

    for (size_t i = 0; i < option_count; i++) {
        lv_obj_t *btn = lv_btn_create(btn_row);
        lv_label_set_text(lv_label_create(btn), tr(option_labels[i])); // units and percentages have no entry and stay as-is
        lv_obj_add_event_cb(btn, click_cb, LV_EVENT_CLICKED, NULL);

        // Explicit LV_STATE_CHECKED styling — see select_button()'s doc
        // comment for why this is needed at all (the default LVGL
        // theme's own checked-state look turned out too subtle to read
        // as "this is the selected option" at a glance on the physical
        // display — real feedback, not a guess: "the currently selected
        // value should be in a different color or dulled out or
        // something like that"). Solid forest green background
        // (0x228B22 — the standard web/X11 "forest green," requested
        // directly by name, not an LVGL built-in LV_PALETTE_* swatch,
        // hence the explicit lv_color_hex() rather than
        // lv_palette_main()) plus white text set on the button itself
        // (LVGL's text_color style property is inherited by children
        // that don't set their own — see LVGL's style-inheritance
        // rules — so this recolors the label created above without
        // needing a second call directly on it) makes the selected
        // option legible and unmistakable in both Light and Dark
        // appearance (see "Light/Dark appearance" in indicator/README.md),
        // not just theoretically distinct.
        lv_obj_set_style_bg_color(btn, lv_color_hex(0x228B22), LV_STATE_CHECKED);
        lv_obj_set_style_bg_opa(btn, LV_OPA_COVER, LV_STATE_CHECKED);
        lv_obj_set_style_text_color(btn, lv_color_white(), LV_STATE_CHECKED);

        buttons_out[i] = btn;
    }
}

// See settings_screen.h for this function's full contract.
void settings_screen_show(void)
{
    s_previous_screen = lv_scr_act();

    s_screen = lv_obj_create(NULL);
    lv_obj_set_flex_flow(s_screen, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(s_screen, 12, 0);

    lv_obj_t *header = lv_obj_create(s_screen);
    lv_obj_set_size(header, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(header, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(header, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);

    lv_obj_t *back_btn = lv_btn_create(header);
    lv_obj_add_event_cb(back_btn, back_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_label_set_text_fmt(lv_label_create(back_btn), LV_SYMBOL_LEFT " %s", tr("Back"));

    lv_obj_t *title_label = lv_label_create(header);
    lv_label_set_text(title_label, tr("Settings"));

    add_category(s_screen, "Appearance", kAppearanceLabels, APPEARANCE_OPTION_COUNT, s_appearance_buttons,
                 appearance_btn_cb);
    // "Tile Order": a single button opening its own page (a list doesn't
    // fit the one-row-of-options shape add_category() builds). Placed
    // right under Appearance, as requested, rather than at the bottom.
    lv_obj_t *order_section = lv_obj_create(s_screen);
    lv_obj_set_size(order_section, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_style_border_width(order_section, 0, 0);
    lv_obj_set_flex_flow(order_section, LV_FLEX_FLOW_COLUMN);
    lv_obj_t *order_label = lv_label_create(order_section);
    lv_label_set_text(order_label, tr("Dashboard"));
    lv_obj_set_style_text_font(order_label, &sensecap_latin_14, 0);
    lv_obj_t *order_btn = lv_btn_create(order_section);
    lv_obj_add_event_cb(order_btn, tile_order_btn_cb, LV_EVENT_CLICKED, NULL);
    lv_label_set_text_fmt(lv_label_create(order_btn), "%s " LV_SYMBOL_RIGHT, tr("Tile Order"));
    add_category(s_screen, "Temperature", kTemperatureLabels, TEMPERATURE_OPTION_COUNT, s_temperature_buttons,
                 temperature_btn_cb);
    add_category(s_screen, "Pressure", kPressureLabels, PRESSURE_OPTION_COUNT, s_pressure_buttons, pressure_btn_cb);
    add_category(s_screen, "Wind Speed", kSpeedLabels, SPEED_OPTION_COUNT, s_speed_buttons, speed_btn_cb);
    add_category(s_screen, "Screen Timeout", kScreenTimeoutLabels, SCREEN_TIMEOUT_OPTION_COUNT,
                 s_screen_timeout_buttons, screen_timeout_btn_cb);
    add_category(s_screen, "Brightness", kBrightnessLabels, BRIGHTNESS_OPTION_COUNT, s_brightness_buttons,
                 brightness_btn_cb);
    // Dims to 10% at night while the idle screen shows (or all night with
    // Screen Timeout Off) — see ui/night_dim.h.
    add_category(s_screen, "Night Dimming", kNightDimLabels, NIGHT_DIM_OPTION_COUNT, s_night_dim_buttons,
                 night_dim_btn_cb);

    // Sync each category's button styling to the currently-saved
    // preference — without this, a returning user would see no option
    // highlighted (or the wrong one) until they tapped something. Plain
    // linear search per category (each *_VALUES array has at most 5
    // entries, so there's no reason for anything fancier); falls back to
    // index 0 if somehow not found, which shouldn't happen since every
    // unit_preferences_t/app_theme_t field only ever holds a value from
    // its own enum, all of which appear in these arrays.
    app_theme_t current_theme = display_get_theme();
    size_t appearance_index = 0;
    for (size_t i = 0; i < APPEARANCE_OPTION_COUNT; i++) {
        if (kAppearanceValues[i] == current_theme) {
            appearance_index = i;
            break;
        }
    }
    select_button(s_appearance_buttons, APPEARANCE_OPTION_COUNT, appearance_index);

    unit_preferences_t prefs = unit_preferences_get();

    size_t temperature_index = 0;
    for (size_t i = 0; i < TEMPERATURE_OPTION_COUNT; i++) {
        if (kTemperatureValues[i] == prefs.temperature) {
            temperature_index = i;
            break;
        }
    }
    select_button(s_temperature_buttons, TEMPERATURE_OPTION_COUNT, temperature_index);

    size_t pressure_index = 0;
    for (size_t i = 0; i < PRESSURE_OPTION_COUNT; i++) {
        if (kPressureValues[i] == prefs.pressure) {
            pressure_index = i;
            break;
        }
    }
    select_button(s_pressure_buttons, PRESSURE_OPTION_COUNT, pressure_index);

    size_t speed_index = 0;
    for (size_t i = 0; i < SPEED_OPTION_COUNT; i++) {
        if (kSpeedValues[i] == prefs.speed) {
            speed_index = i;
            break;
        }
    }
    select_button(s_speed_buttons, SPEED_OPTION_COUNT, speed_index);

    screen_timeout_t current_timeout = idle_screen_get_timeout();
    size_t screen_timeout_index = 0;
    for (size_t i = 0; i < SCREEN_TIMEOUT_OPTION_COUNT; i++) {
        if (kScreenTimeoutValues[i] == current_timeout) {
            screen_timeout_index = i;
            break;
        }
    }
    select_button(s_screen_timeout_buttons, SCREEN_TIMEOUT_OPTION_COUNT, screen_timeout_index);

    brightness_level_t current_level = night_dim_get_brightness();
    size_t brightness_index = BRIGHTNESS_OPTION_COUNT - 1;
    for (size_t i = 0; i < BRIGHTNESS_OPTION_COUNT; i++) {
        if (kBrightnessValues[i] == current_level) {
            brightness_index = i;
            break;
        }
    }
    select_button(s_brightness_buttons, BRIGHTNESS_OPTION_COUNT, brightness_index);

    night_dim_t current_night = night_dim_get_schedule();
    size_t night_index = 0;
    for (size_t i = 0; i < NIGHT_DIM_OPTION_COUNT; i++) {
        if (kNightDimValues[i] == current_night) {
            night_index = i;
            break;
        }
    }
    select_button(s_night_dim_buttons, NIGHT_DIM_OPTION_COUNT, night_index);

    lv_scr_load(s_screen);
}
