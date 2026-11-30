#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>

#include "net/sensecap_client.h"

// One local day's summary and the station records computed from many of
// them — the Records card, plus month-to-date degree days for the Derived
// card. A C port of apache/cgi-bin/_records.py's summarize/compute steps
// and Models/RecordsStore.swift's DayRecord/StationRecords. Pure;
// host-testable. Persistence lives in storage/records_store.h.

// One day's summary, raw units (°C, m/s, mm).
typedef struct {
    // Local day number: days since 1970-01-01 in the station's local time.
    int32_t day;
    float tmax, tmin, gust, rain;
    // Which of the fields above had readings (DAY_RECORD_HAS_* bits).
    uint8_t flags;
} day_record_t;

// day_record_t.flags bits. Fixed.
#define DAY_RECORD_HAS_TEMP 0x01
#define DAY_RECORD_HAS_GUST 0x02
#define DAY_RECORD_HAS_RAIN 0x04

// One record value and the local day it was set on.
typedef struct {
    bool valid;
    double value;
    int32_t day;
} day_record_entry_t;

// The station's records, across every summarized day.
typedef struct {
    day_record_entry_t high, low, gust, wettest;
    // Earliest day with data, and how many days had any.
    int32_t since_day;
    int day_count;
    // This month's (up to today) heating/cooling degree days, °C·days.
    double month_heating, month_cooling;
} station_records_t;

// The local day number of a real timestamp.
// t: Unix seconds; utc_offset_s: seconds east of UTC.
// Returns: days since 1970-01-01 local.
int32_t day_records_day_number(time_t t, long utc_offset_s);

// The real timestamp of a local day's midnight.
// day: local day number; utc_offset_s: seconds east of UTC.
time_t day_records_day_start(int32_t day, long utc_offset_s);

// Folds one measurement's readings into a day's summary, counting only
// readings in [start, end). Rain ("4213") sums only non-negative steps of
// the since-reset counter, so a reset can't count as negative rain.
// record: updated in place (its day is left alone); must not be NULL.
// measurement_id: "4097", "4191" or "4213" (others are ignored).
// points: ascending by time; count may be 0.
void day_records_add_series(day_record_t *record, const char *measurement_id,
                            const sensecap_history_point_t *points, size_t count, time_t start, time_t end);

// Computes the records across `count` days (any order; days with no
// flags are skipped), with month-to-date degree days for `today`.
// out: filled in; must not be NULL.
void day_records_compute(const day_record_t *days, size_t count, int32_t today, station_records_t *out);

// A local day number as "Jun 3" (or "Jun 3, 2025" when not this year).
// day/today: local day numbers; out/out_size: destination buffer.
void day_records_format_day(int32_t day, int32_t today, char *out, size_t out_size);
