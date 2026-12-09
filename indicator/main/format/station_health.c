#include "station_health.h"

#include <stdio.h>
#include <string.h>
#include "lvgl.h"
#include "format/i18n.h"

// Epoch time of 2020-01-01T00:00:00Z — any clock reading before it means
// SNTP hasn't set the time yet, so "how old is this reading" is meaningless.
#define CLOCK_VALID_AFTER ((time_t)1577836800)

// Appends one line to the banner text, with a newline before every line
// but the first.
// out, out_size: the banner buffer and its capacity; must not be NULL.
// line: the NUL-terminated line to append; must not be NULL.
// Returns: nothing (void). Text that doesn't fit is truncated.
static void append_line(char *out, size_t out_size, const char *line)
{
    size_t used = strlen(out);
    if (used >= out_size - 1) {
        return;
    }
    snprintf(out + used, out_size - used, "%s%s", used > 0 ? "\n" : "", line);
}

// See station_health.h for this function's full contract.
size_t station_health_format(char *out, size_t out_size, time_t latest_utc, const sensecap_station_status_t *status,
                             time_t now_utc, long local_offset_seconds)
{
    out[0] = '\0';
    size_t count = 0;
    char line[96];

    long threshold = STATION_HEALTH_MIN_STALE_SECONDS;
    if (status != NULL && status->report_interval_minutes > 0) {
        long by_interval = (long)STATION_HEALTH_STALE_REPORT_INTERVALS * status->report_interval_minutes * 60;
        if (by_interval > threshold) threshold = by_interval;
    }

    bool stale = latest_utc > 0 && now_utc >= CLOCK_VALID_AFTER && difftime(now_utc, latest_utc) > threshold;
    if (stale) {
        time_t latest_local = latest_utc + local_offset_seconds;
        time_t now_local = now_utc + local_offset_seconds;
        struct tm latest_tm;
        struct tm now_tm;
        gmtime_r(&latest_local, &latest_tm);
        gmtime_r(&now_local, &now_tm);
        char when[24];
        bool same_day = latest_tm.tm_year == now_tm.tm_year && latest_tm.tm_yday == now_tm.tm_yday;
        char pattern[16]; // the time alone, or the language's short date then the time
        snprintf(pattern, sizeof(pattern), "%s%s", same_day ? "" : i18n_numeric_date_format(false),
                 same_day ? "%H:%M" : " %H:%M");
        strftime(when, sizeof(when), pattern, &latest_tm);
        char format[96]; // the symbol plus the translated "since %s" pattern
        snprintf(format, sizeof(format), LV_SYMBOL_WARNING " %s", tr("No new readings since %s"));
        snprintf(line, sizeof(line), format, when);
        append_line(out, out_size, line);
        count++;
    } else if (status != NULL && !status->online) {
        snprintf(line, sizeof(line), LV_SYMBOL_WARNING " %s", tr("SenseCAP reports the station offline"));
        append_line(out, out_size, line);
        count++;
    }

    if (status != NULL && status->battery_low) {
        if (status->battery_percent >= 0) {
            char format[96]; // the symbol plus the translated "(%d%%)" pattern
            snprintf(format, sizeof(format), LV_SYMBOL_BATTERY_1 " %s", tr("Station battery low (%d%%)"));
            snprintf(line, sizeof(line), format, status->battery_percent);
        } else {
            snprintf(line, sizeof(line), LV_SYMBOL_BATTERY_1 " %s", tr("Station battery low"));
        }
        append_line(out, out_size, line);
        count++;
    }
    return count;
}
