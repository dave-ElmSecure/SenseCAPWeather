#include "http_time.h"

#include <stdio.h>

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

time_t http_time_parse_iso8601_utc(const char *iso_time)
{
    int year, month, day, hour, minute, second;
    if (sscanf(iso_time, "%d-%d-%dT%d:%d:%d", &year, &month, &day, &hour, &minute, &second) != 6) {
        return 0;
    }
    return tm_utc_to_time(year, month, day, hour, minute, second);
}

time_t http_time_parse_open_meteo(const char *naive_time)
{
    int year, month, day, hour, minute;
    if (sscanf(naive_time, "%d-%d-%dT%d:%d", &year, &month, &day, &hour, &minute) != 5) {
        return 0;
    }
    return tm_utc_to_time(year, month, day, hour, minute, 0);
}
