#include "idle_screen.h"
#include "night_dim.h"

#include <stdio.h>
#include <time.h>
#include "lvgl.h"
#include "dashboard_tileview.h"
#include "../format/local_time.h"
#include "format/i18n.h"
#include "fonts/sensecap_fonts.h"

// The currently-applied screen timeout — see idle_screen_set_timeout()/
// idle_screen_get_timeout() in idle_screen.h. Defaults to
// SCREEN_TIMEOUT_10S (this module's original, pre-Settings-row fixed
// timeout) until idle_screen_init() loads whatever was actually saved
// (or that same default, if nothing was ever saved — see
// storage/screen_timeout_store.h).
static screen_timeout_t s_timeout = SCREEN_TIMEOUT_10S;

// Converts a screen_timeout_t into the number of milliseconds of no
// touch input idle_timer_cb() should wait before switching to the idle
// screen — the numeric duration behind each of the five options offered
// on ui/settings_screen.h's Screen Timeout row.
// timeout: the timeout to convert; must be one of the four
// duration-bearing screen_timeout_t values (SCREEN_TIMEOUT_10S/_30S/
// _1MIN/_10MIN). SCREEN_TIMEOUT_OFF has no meaningful millisecond value
// — idle_timer_cb() checks for it separately, before ever calling this
// function, rather than relying on any particular value this function
// might return for it.
// Returns: the duration in milliseconds (10000/30000/60000/600000).
static uint32_t timeout_to_ms(screen_timeout_t timeout)
{
    switch (timeout) {
    case SCREEN_TIMEOUT_10S: return 10000;
    case SCREEN_TIMEOUT_30S: return 30000;
    case SCREEN_TIMEOUT_1MIN: return 60000;
    case SCREEN_TIMEOUT_10MIN: return 10 * 60000;
    case SCREEN_TIMEOUT_OFF:
    default: return 0; // never actually compared against — see idle_timer_cb()'s own SCREEN_TIMEOUT_OFF check
    }
}

// How often idle_timer_cb() polls lv_disp_get_inactive_time() and, while
// idle, refreshes the idle screen's date/time/temperature text. Fixed at
// 1000 (1 second) — frequent enough that returning from idle feels
// immediate (at most this long after the touch that ends it), without
// polling so often it's wasted work. Not user-configurable.
#define IDLE_POLL_INTERVAL_MS 1000

// The idle screen object, created once in idle_screen_init() and never
// destroyed for the life of the program (same "created once, shown/
// hidden via lv_scr_load(), never recreated" pattern as the dashboard's
// own root screen — see ui/dashboard_tileview.c). NULL until
// idle_screen_init() runs.
static lv_obj_t *s_idle_screen = NULL;
// The idle screen's time label (e.g. "15:47"), in the large
// &lv_font_montserrat_48 font — the visual headline of this screen,
// shown above s_date_label; requested directly: "make the time bigger
// and above the date." NULL until idle_screen_init() runs.
static lv_obj_t *s_time_label = NULL;
// The idle screen's date label (e.g. "08/25/26"), in the smaller
// &sensecap_latin_24 font, shown below s_time_label. NULL until
// idle_screen_init() runs.
static lv_obj_t *s_date_label = NULL;
// The idle screen's current Temperature label (e.g. "72 °F"), in
// the same large &lv_font_montserrat_48 font as s_time_label — requested
// directly: "make the temperature bigger" — or "--" when no temperature
// reading is currently cached (see dashboard_tileview_get_temperature()).
// NULL until idle_screen_init() runs.
static lv_obj_t *s_temperature_label = NULL;

// The screen that was active immediately before idle_timer_cb() switched
// to the idle screen — restored by that same function on the next touch.
// NULL whenever s_is_idle is false.
static lv_obj_t *s_previous_screen = NULL;
// Whether the idle screen is the one currently loaded
// (lv_scr_act() == s_idle_screen) — tracked as its own flag (rather than
// comparing lv_scr_act() against s_idle_screen on every poll) purely for
// readability in idle_timer_cb() below.
static bool s_is_idle = false;

// Refreshes the idle screen's time, date, and temperature labels to
// their current values.
// Called once, immediately, whenever idle_timer_cb() switches the idle
// screen on, and again on every poll tick for as long as it remains
// showing — so a long idle period still shows a live, advancing clock,
// and picks up whatever the dashboard's own 5-minute background refresh
// (app_main.c's refresh_task()) most recently fetched for Air
// Temperature, without needing a touch first to "wake up" and notice.
// Time/date are shown in the station's own local timezone, not UTC —
// see format/local_time.h's doc comment for how local_time_now() does
// that without touching this process's own TZ.
// Takes no arguments.
// Returns: nothing (void).
static void update_idle_content(void)
{
    time_t now = local_time_now();
    struct tm now_tm;
    localtime_r(&now, &now_tm);

    // 24-hour time with no seconds, and mm/dd/yy date — split into two
    // separately-styled labels (see s_time_label/s_date_label's doc
    // comments) rather than ui/dashboard_tileview.c's single combined
    // corner-clock label, but the same underlying format for each part.
    char time_text[8]; // "HH:MM" is 5 chars + NUL, with headroom
    strftime(time_text, sizeof(time_text), "%H:%M", &now_tm);
    lv_label_set_text(s_time_label, time_text);

    char date_text[16]; // "mm/dd/yy" (or the language's day-first order) is 8 chars + NUL, with headroom
    strftime(date_text, sizeof(date_text), i18n_numeric_date_format(true), &now_tm);
    lv_label_set_text(s_date_label, date_text);

    double value;
    const char *unit;
    if (dashboard_tileview_get_temperature(&value, &unit)) {
        char temperature_text[32];
        // Mirrors tile.c's format_value_into()'s trailing-zero
        // trimming logic in spirit (whole numbers show no decimal), but
        // simplified to a fixed one-decimal-or-none rule since this
        // label doesn't need that function's exact two-decimal-max
        // behavior — duplicated rather than shared, matching this
        // repo's no-shared-code-between-files convention noted
        // elsewhere in this app.
        if (value == (double)(long)value) {
            snprintf(temperature_text, sizeof(temperature_text), "%ld %s", (long)value, unit);
        } else {
            snprintf(temperature_text, sizeof(temperature_text), "%.1f %s", value, unit);
        }
        lv_label_set_text(s_temperature_label, temperature_text);
    } else {
        // No Temperature reading cached yet (e.g. this idle period
        // started before the very first successful dashboard refresh) —
        // shown rather than leaving stale/blank text.
        lv_label_set_text(s_temperature_label, "--");
    }
}

// Switches to the idle screen, remembering whatever was active so the
// next touch can restore it.
// Takes no arguments.
// Returns: nothing (void).
static void enter_idle(void)
{
    s_previous_screen = lv_scr_act();
    update_idle_content();
    lv_scr_load(s_idle_screen);
    s_is_idle = true;
    night_dim_update(); // may dim now — see ui/night_dim.h
}

// Restores whatever screen was active before enter_idle() switched away
// from it.
// Takes no arguments.
// Returns: nothing (void).
static void exit_idle(void)
{
    if (s_previous_screen != NULL) {
        lv_scr_load(s_previous_screen);
        s_previous_screen = NULL;
    }
    s_is_idle = false;
    night_dim_update(); // back to the normal brightness — see ui/night_dim.h
}

// lv_timer callback — polls LVGL's own built-in inactivity tracking and
// transitions in/out of the idle screen accordingly, against whatever
// s_timeout currently is. Runs on lvgl_task (inside lv_timer_handler(),
// which board/display_init.c's lvgl_task already pumps every 10ms), so
// touching LVGL objects and calling lv_scr_load() here needs no
// display_lvgl_lock()/unlock() — same as any other LVGL event/timer
// callback.
//
// SCREEN_TIMEOUT_OFF is handled as its own case, not via
// timeout_to_ms() (which has no meaningful value for it): the idle
// screen is never entered while s_timeout is Off, and if the user
// switches to Off during an idle period it's exited immediately here
// too — belt-and-suspenders alongside idle_screen_set_timeout()'s own
// identical immediate-exit handling, since idle_screen_set_timeout()
// only runs once, at the moment Off is picked, while this poll runs
// continuously and would otherwise be the thing keeping the idle screen
// showing every tick after that regardless.
// timer: the lv_timer_t that fired; unused (this app only has one such
// timer, so there's nothing to distinguish).
// Returns: nothing (void) — matches lv_timer_cb_t's signature.
static void idle_timer_cb(lv_timer_t *timer)
{
    (void)timer;

    if (s_timeout == SCREEN_TIMEOUT_OFF) {
        if (s_is_idle) {
            exit_idle();
        }
        return;
    }

    uint32_t inactive_ms = lv_disp_get_inactive_time(lv_disp_get_default());
    uint32_t timeout_ms = timeout_to_ms(s_timeout);

    if (!s_is_idle && inactive_ms >= timeout_ms) {
        enter_idle();
    } else if (s_is_idle && inactive_ms < timeout_ms) {
        exit_idle();
    }

    if (s_is_idle) {
        update_idle_content();
    }
}

// See idle_screen.h for this function's full contract.
void idle_screen_init(void)
{
    // Loaded before this screen's own objects are created purely for
    // tidiness (no functional ordering requirement — s_timeout isn't
    // read until idle_timer_cb()'s first tick, well after this function
    // returns); falls back to SCREEN_TIMEOUT_10S on its own if nothing
    // was ever saved (see storage/screen_timeout_store.h's doc comment).
    screen_timeout_store_load(&s_timeout);

    s_idle_screen = lv_obj_create(NULL);
    lv_obj_set_flex_flow(s_idle_screen, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(s_idle_screen, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_row(s_idle_screen, 12, 0);

    // Creation order matches display order top-to-bottom under
    // s_idle_screen's LV_FLEX_FLOW_COLUMN: time (large), date (smaller),
    // temperature (large) — requested directly: "make the time bigger
    // and above the date and make the temperature bigger."
    s_time_label = lv_label_create(s_idle_screen);
    lv_obj_set_style_text_font(s_time_label, &lv_font_montserrat_48, 0);

    s_date_label = lv_label_create(s_idle_screen);
    lv_obj_set_style_text_font(s_date_label, &sensecap_latin_24, 0);

    s_temperature_label = lv_label_create(s_idle_screen);
    lv_obj_set_style_text_font(s_temperature_label, &lv_font_montserrat_48, 0);

    update_idle_content(); // populate before the first timer tick, in case anything ever inspects it early

    lv_timer_create(idle_timer_cb, IDLE_POLL_INTERVAL_MS, NULL);
    // The saved timeout was just loaded; Off changes when night dimming
    // applies (all night) — see ui/night_dim.h.
    night_dim_update();
}

// See idle_screen.h for this function's full argument/return-value
// contract.
void idle_screen_set_timeout(screen_timeout_t timeout)
{
    s_timeout = timeout;
    if (timeout == SCREEN_TIMEOUT_OFF && s_is_idle) {
        exit_idle();
    }
    night_dim_update(); // Off means "dim all night" — see ui/night_dim.h
}

// See idle_screen.h for this function's full argument/return-value
// contract.
bool idle_screen_is_idle(void)
{
    return s_is_idle;
}

// See idle_screen.h for this function's full argument/return-value
// contract.
screen_timeout_t idle_screen_get_timeout(void)
{
    return s_timeout;
}
