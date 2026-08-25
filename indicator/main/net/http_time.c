#include "http_time.h"

#include <stdio.h>

// Converts a broken-down UTC calendar date/time into a UTC time_t via
// mktime() (see http_time.h's doc comment on why timegm() isn't used).
// year: full 4-digit calendar year (e.g. 2026); no explicit range check —
//   any value mktime()/struct tm can represent is accepted.
// month: 1-12 (January = 1), converted internally to struct tm's 0-11.
// day: 1-31 (day of month, per the given month/year).
// hour: 0-23.
// minute: 0-59.
// second: 0-59 (leap seconds, if ever passed, are not specially handled).
// Returns: the equivalent UTC time_t (seconds since the Unix epoch);
// relies on the process TZ already being "UTC0" (set once in
// app_main.c) so mktime()'s local-time interpretation is actually UTC.
static time_t tm_utc_to_time(int year, int month, int day, int hour, int minute, int second)
{
    struct tm tm_utc = {0};
    tm_utc.tm_year = year - 1900;
    tm_utc.tm_mon = month - 1;
    tm_utc.tm_mday = day;
    tm_utc.tm_hour = hour;
    tm_utc.tm_min = minute;
    tm_utc.tm_sec = second;
    tm_utc.tm_isdst = 0;
    return mktime(&tm_utc);
}

// See http_time.h for this function's full argument/return-value
// contract.
time_t http_time_parse_iso8601_utc(const char *iso_time)
{
    int year, month, day, hour, minute, second;
    if (sscanf(iso_time, "%d-%d-%dT%d:%d:%d", &year, &month, &day, &hour, &minute, &second) != 6) {
        return 0;
    }
    return tm_utc_to_time(year, month, day, hour, minute, second);
}

// See http_time.h for this function's full argument/return-value
// contract.
time_t http_time_parse_open_meteo(const char *naive_time)
{
    int year, month, day, hour, minute;
    if (sscanf(naive_time, "%d-%d-%dT%d:%d", &year, &month, &day, &hour, &minute) != 5) {
        return 0;
    }
    return tm_utc_to_time(year, month, day, hour, minute, 0);
}
