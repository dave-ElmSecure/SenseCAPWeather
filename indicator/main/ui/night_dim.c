#include "night_dim.h"

#include <time.h>
#include "lvgl.h"
#include "idle_screen.h"
#include "../board/backlight.h"
#include "../format/local_time.h"

// How often the night window is re-checked, in milliseconds: 30 seconds,
// so dimming starts/ends within half a minute of the hour.
#define NIGHT_DIM_POLL_MS 30000

// Epoch time of 2020-01-01T00:00:00Z — before it, SNTP hasn't set the
// clock yet, so "is it night" can't be answered (never dims then).
#define CLOCK_VALID_AFTER ((time_t)1577836800)

// The choices in effect (loaded by night_dim_init(), changed by the
// setters). Defaults match brightness_store_load()'s.
static brightness_level_t s_level = BRIGHTNESS_100;
static night_dim_t s_night = NIGHT_DIM_OFF;

// The last percentage sent to the backlight, or -1 before the first —
// so the 30-second timer only touches LEDC when the level changes.
static int s_applied_percent = -1;

// Start and end hour (local, 0–23) of each night window, indexed by
// night_dim_t; NIGHT_DIM_OFF's entry is unused. The window is
// [start, end), wrapping past midnight.
static const int WINDOW_START_HOUR[] = {0, 21, 22, 23};
static const int WINDOW_END_HOUR[] = {0, 6, 7, 7};

// See night_dim.h for this function's full contract.
bool night_dim_is_night_hour(night_dim_t night, int hour)
{
    if (night == NIGHT_DIM_OFF || (unsigned)night > NIGHT_DIM_11PM_7AM) {
        return false;
    }
    int start = WINDOW_START_HOUR[night];
    int end = WINDOW_END_HOUR[night];
    return start > end ? (hour >= start || hour < end) : (hour >= start && hour < end);
}

// See night_dim.h for this function's full contract.
void night_dim_update(void)
{
    int percent = brightness_level_percent(s_level);
    if (s_night != NIGHT_DIM_OFF && time(NULL) >= CLOCK_VALID_AFTER) {
        time_t local = local_time_now();
        struct tm local_tm;
        gmtime_r(&local, &local_tm); // local_time_now() is already offset — see format/local_time.h
        bool idle_or_always_on = idle_screen_is_idle() || idle_screen_get_timeout() == SCREEN_TIMEOUT_OFF;
        if (idle_or_always_on && night_dim_is_night_hour(s_night, local_tm.tm_hour) && percent > NIGHT_DIM_PERCENT) {
            percent = NIGHT_DIM_PERCENT;
        }
    }
    if (percent != s_applied_percent) {
        backlight_set_percent((uint8_t)percent);
        s_applied_percent = percent;
    }
}

// lv_timer callback — re-checks the night window.
// timer: the lv_timer_t that fired; unused.
// Returns: nothing (void) — matches lv_timer_cb_t's signature.
static void night_dim_timer_cb(lv_timer_t *timer)
{
    (void)timer;
    night_dim_update();
}

// See night_dim.h for this function's full contract.
void night_dim_init(void)
{
    brightness_store_load(&s_level, &s_night);
    night_dim_update();
    lv_timer_create(night_dim_timer_cb, NIGHT_DIM_POLL_MS, NULL);
}

// See night_dim.h for this function's full contract.
void night_dim_set_brightness(brightness_level_t level)
{
    s_level = level;
    night_dim_update();
}

// See night_dim.h for this function's full contract.
void night_dim_set_schedule(night_dim_t night)
{
    s_night = night;
    night_dim_update();
}

// See night_dim.h for this function's full contract.
brightness_level_t night_dim_get_brightness(void)
{
    return s_level;
}

// See night_dim.h for this function's full contract.
night_dim_t night_dim_get_schedule(void)
{
    return s_night;
}
