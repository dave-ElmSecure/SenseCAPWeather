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
// provide across configs.
// iso_time: a NUL-terminated string expected to start with
// "YYYY-MM-DDTHH:MM:SS" (any trailing ".mmm"/"Z"/other suffix is ignored,
// not validated). Must not be NULL. Any string that doesn't match this
// prefix shape (including one that's NULL... no, must not be NULL) fails
// to parse.
// Returns: the parsed moment as a UTC time_t (seconds since the Unix
// epoch, a positive value for any real calendar date this API would
// return) on success, or 0 if `iso_time` doesn't match the expected
// prefix shape. 0 is also technically a valid time_t (1970-01-01
// 00:00:00 UTC) but is never a real SenseCAP/Open-Meteo timestamp, so
// callers may treat it as "parse failed."
time_t http_time_parse_iso8601_utc(const char *iso_time);

// Parses Open-Meteo's naive "YYYY-MM-DDTHH:mm" wall-clock string (no
// seconds, no offset — this app always requests Open-Meteo data in UTC,
// see air_quality_client.c) into a UTC time_t, same TZ assumption as
// above.
// naive_time: a NUL-terminated string expected to match
// "YYYY-MM-DDTHH:mm" exactly (no seconds, no timezone suffix). Must not
// be NULL.
// Returns: the parsed moment as a UTC time_t (seconds since the Unix
// epoch) on success, or 0 if `naive_time` doesn't match the expected
// shape — same "0 means parse failed in practice" caveat as
// http_time_parse_iso8601_utc() above.
time_t http_time_parse_open_meteo(const char *naive_time);
