#include "trend.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "unit_preferences.h"
#include "format/i18n.h"

// See trend.h for this function's full contract.
bool trend_applies(const char *measurement_id)
{
    return strcmp(measurement_id, "4097") == 0 || strcmp(measurement_id, "4101") == 0;
}

// See trend.h for this function's full contract.
bool trend_compute(const sensecap_history_point_t *points, size_t count, double *out_from, double *out_to)
{
    if (count < 2) {
        return false;
    }
    time_t target = points[count - 1].time - TREND_WINDOW_SECONDS;
    bool found = false;
    double best_distance = 0;
    double best_value = 0;
    for (size_t i = 0; i + 1 < count; i++) {
        double distance = fabs(difftime(points[i].time, target));
        if (distance <= TREND_TOLERANCE_SECONDS && (!found || distance < best_distance)) {
            found = true;
            best_distance = distance;
            best_value = points[i].value;
        }
    }
    if (found) {
        *out_from = best_value;
        *out_to = points[count - 1].value;
    }
    return found;
}

// See trend.h for this function's full contract.
void trend_format(char *out, size_t out_size, const char *measurement_id, double from, double to,
                  const char *fallback_unit)
{
    double from_display;
    double to_display;
    const char *unit;
    unit_preferences_apply(measurement_id, from, fallback_unit, &from_display, &unit);
    unit_preferences_apply(measurement_id, to, fallback_unit, &to_display, &unit);
    int decimals = strcmp(unit, "inHg") == 0 ? 2 : 1;

    char number[24];
    snprintf(number, sizeof(number), "%+.*f", decimals, to_display - from_display);
    // A change that rounds to zero would otherwise read "+0.0"/"-0.0".
    if (atof(number) == 0.0) {
        snprintf(number, sizeof(number), "%.*f", decimals, 0.0);
    }
    if (unit[0] != '\0') {
        char change[32]; // the signed number and its unit, e.g. "+1.2 hPa"
        snprintf(change, sizeof(change), "%s %s", number, unit);
        snprintf(out, out_size, tr("%s in 3h"), change);
    } else {
        snprintf(out, out_size, tr("%s in 3h"), number);
    }
}
