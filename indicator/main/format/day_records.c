#include "day_records.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "derived.h"
#include "format/i18n.h"

// Seconds per day. Fixed.
#define DAY_S 86400LL

// See day_records.h for this function's full contract.
int32_t day_records_day_number(time_t t, long utc_offset_s)
{
    long long local = (long long)t + utc_offset_s;
    return (int32_t)(local >= 0 ? local / DAY_S : -((-local + DAY_S - 1) / DAY_S));
}

// See day_records.h for this function's full contract.
time_t day_records_day_start(int32_t day, long utc_offset_s)
{
    return (time_t)((long long)day * DAY_S - utc_offset_s);
}

// See day_records.h for this function's full contract.
void day_records_add_series(day_record_t *record, const char *measurement_id,
                            const sensecap_history_point_t *points, size_t count, time_t start, time_t end)
{
    bool is_temp = strcmp(measurement_id, "4097") == 0;
    bool is_gust = strcmp(measurement_id, "4191") == 0;
    bool is_rain = strcmp(measurement_id, "4213") == 0;
    bool have_previous = false;
    double previous = 0, rain = 0;
    for (size_t i = 0; i < count; i++) {
        if (points[i].time < start || points[i].time >= end) continue;
        float v = (float)points[i].value;
        if (is_temp) {
            if (!(record->flags & DAY_RECORD_HAS_TEMP)) {
                record->tmax = record->tmin = v;
                record->flags |= DAY_RECORD_HAS_TEMP;
            } else {
                if (v > record->tmax) record->tmax = v;
                if (v < record->tmin) record->tmin = v;
            }
        } else if (is_gust) {
            if (!(record->flags & DAY_RECORD_HAS_GUST) || v > record->gust) record->gust = v;
            record->flags |= DAY_RECORD_HAS_GUST;
        } else if (is_rain) {
            if (have_previous && points[i].value > previous) rain += points[i].value - previous;
            previous = points[i].value;
            have_previous = true;
            record->flags |= DAY_RECORD_HAS_RAIN;
        }
    }
    if (is_rain && have_previous) {
        record->rain = (float)(round(rain * 100) / 100);
    }
}

// See day_records.h for this function's full contract.
void day_records_compute(const day_record_t *days, size_t count, int32_t today, station_records_t *out)
{
    memset(out, 0, sizeof(*out));
    time_t now_ts = (time_t)((long long)today * DAY_S);
    struct tm today_tm;
    gmtime_r(&now_ts, &today_tm);
    for (size_t i = 0; i < count; i++) {
        const day_record_t *d = &days[i];
        if (d->flags == 0) continue;
        if (out->day_count == 0 || d->day < out->since_day) out->since_day = d->day;
        out->day_count++;
        if (d->flags & DAY_RECORD_HAS_TEMP) {
            if (!out->high.valid || d->tmax > out->high.value) out->high = (day_record_entry_t){true, d->tmax, d->day};
            if (!out->low.valid || d->tmin < out->low.value) out->low = (day_record_entry_t){true, d->tmin, d->day};
            time_t ts = (time_t)((long long)d->day * DAY_S);
            struct tm tm;
            gmtime_r(&ts, &tm);
            if (d->day <= today && tm.tm_year == today_tm.tm_year && tm.tm_mon == today_tm.tm_mon) {
                double heating, cooling;
                derived_degree_days(d->tmin, d->tmax, &heating, &cooling);
                out->month_heating += heating;
                out->month_cooling += cooling;
            }
        }
        if ((d->flags & DAY_RECORD_HAS_GUST) && (!out->gust.valid || d->gust > out->gust.value)) {
            out->gust = (day_record_entry_t){true, d->gust, d->day};
        }
        if ((d->flags & DAY_RECORD_HAS_RAIN) && d->rain > 0 && (!out->wettest.valid || d->rain > out->wettest.value)) {
            out->wettest = (day_record_entry_t){true, d->rain, d->day};
        }
    }
}

// See day_records.h for this function's full contract.
void day_records_format_day(int32_t day, int32_t today, char *out, size_t out_size)
{
    time_t ts = (time_t)((long long)day * DAY_S);
    time_t now_ts = (time_t)((long long)today * DAY_S);
    struct tm tm, now_tm;
    gmtime_r(&ts, &tm);
    gmtime_r(&now_ts, &now_tm);
    // In the UI's language (format/i18n.c), not strftime's English-only %b.
    i18n_format_month_day(tm.tm_mon, tm.tm_mday, tm.tm_year == now_tm.tm_year ? -1 : tm.tm_year + 1900, out,
                          out_size);
}
