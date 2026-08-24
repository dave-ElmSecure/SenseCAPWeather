#pragma once

#include <time.h>

// Shared timestamp parsing for sensecap_client.c and air_quality_client.c
// — both APIs return UTC wall-clock strings in slightly different shapes,
// but the underlying conversion (struct tm -> UTC time_t) is the same, so
// it lives here once rather than duplicated per client.

// Parses SenseCAP's "YYYY-MM-DDTHH:MM:SS(.mmm)Z"-shaped timestamp into a
// UTC time_t. Relies on the process TZ being set to "UTC0" (app_main.c
// does this once at startup) since it goes through mktime() rather than
// the BSD timegm() extension, which ESP-IDF's newlib doesn't reliably
// provide across configs. Returns 0 if `iso_time` doesn't parse.
time_t http_time_parse_iso8601_utc(const char *iso_time);

// Parses Open-Meteo's naive "YYYY-MM-DDTHH:mm" wall-clock string (no
// seconds, no offset — this app always requests Open-Meteo data in UTC,
// see air_quality_client.c) into a UTC time_t, same TZ assumption as
// above. Returns 0 if `naive_time` doesn't parse.
time_t http_time_parse_open_meteo(const char *naive_time);
