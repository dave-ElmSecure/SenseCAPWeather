#include "wind_rose.h"

#include <math.h>
#include <string.h>

// See wind_rose.h.
const double WIND_ROSE_BAND_EDGES_MPS[WIND_ROSE_BANDS] = {0.5, 2, 4, 6, 8};

// See wind_rose.h.
const char *const WIND_ROSE_SECTOR_NAMES[WIND_ROSE_SECTORS] = {
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
};

// See wind_rose.h for this function's full contract.
void wind_rose_init(wind_rose_t *rose)
{
    memset(rose, 0, sizeof(*rose));
}

// See wind_rose.h for this function's full contract.
void wind_rose_add(wind_rose_t *rose, double direction_deg, double speed_mps)
{
    const double width = 360.0 / WIND_ROSE_SECTORS;
    rose->total++;
    if (speed_mps < WIND_ROSE_CALM_MPS) {
        rose->calm++;
        return;
    }
    double d = fmod(direction_deg, 360.0);
    if (d < 0) d += 360.0;
    int sector = (int)((d + width / 2) / width) % WIND_ROSE_SECTORS;
    int band = 0;
    for (int b = 0; b < WIND_ROSE_BANDS; b++) {
        if (speed_mps >= WIND_ROSE_BAND_EDGES_MPS[b]) band = b;
    }
    rose->counts[sector][band]++;
}

// Absolute difference of two timestamps, seconds.
static long long gap(time_t a, time_t b)
{
    return a > b ? (long long)(a - b) : (long long)(b - a);
}

// See wind_rose.h for this function's full contract.
void wind_rose_from_series(const sensecap_history_point_t *directions, size_t direction_count,
                           const sensecap_history_point_t *speeds, size_t speed_count, wind_rose_t *out)
{
    wind_rose_init(out);
    if (direction_count == 0) {
        return;
    }
    size_t i = 0;
    for (size_t s = 0; s < speed_count; s++) {
        time_t t = speeds[s].time;
        while (i + 1 < direction_count && gap(directions[i + 1].time, t) <= gap(directions[i].time, t)) {
            i++;
        }
        if (gap(directions[i].time, t) <= WIND_ROSE_PAIR_TOLERANCE_S) {
            wind_rose_add(out, directions[i].value, speeds[s].value);
        }
    }
}

// See wind_rose.h for this function's full contract.
int wind_rose_prevailing_sector(const wind_rose_t *rose)
{
    int best = -1, best_total = 0;
    for (int s = 0; s < WIND_ROSE_SECTORS; s++) {
        int total = 0;
        for (int b = 0; b < WIND_ROSE_BANDS; b++) total += rose->counts[s][b];
        if (total > best_total) {
            best_total = total;
            best = s;
        }
    }
    return best;
}
