#pragma once

#include <stddef.h>

#include "net/sensecap_client.h"

// How often the wind blew from each direction, and how hard, over the
// last 24 hours — the Wind Rose card. A C port of
// apache/cgi-bin/_wind_rose.py's binning and Models/WindRose.swift.

// Compass sectors: 16 of 22.5°, sector 0 centred on north. Fixed.
#define WIND_ROSE_SECTORS 16
// Speed bands; lower edges in WIND_ROSE_BAND_EDGES_MPS. Fixed.
#define WIND_ROSE_BANDS 5
// Below this speed, m/s, a reading counts as calm. Fixed.
#define WIND_ROSE_CALM_MPS 0.5
// Largest gap between a speed and its paired direction reading, seconds.
#define WIND_ROSE_PAIR_TOLERANCE_S 60

// Lower edges of the speed bands, m/s: 0.5–2, 2–4, 4–6, 6–8, ≥ 8.
extern const double WIND_ROSE_BAND_EDGES_MPS[WIND_ROSE_BANDS];

// Compass-point names of the sectors, clockwise from north.
extern const char *const WIND_ROSE_SECTOR_NAMES[WIND_ROSE_SECTORS];

// The binned counts.
typedef struct {
    // Readings per sector per speed band.
    int counts[WIND_ROSE_SECTORS][WIND_ROSE_BANDS];
    // Readings below WIND_ROSE_CALM_MPS.
    int calm;
    // All paired readings, calm included.
    int total;
} wind_rose_t;

// Zeroes a rose. rose: must not be NULL.
void wind_rose_init(wind_rose_t *rose);

// Adds one (direction, speed) reading.
// rose: must not be NULL; direction_deg: any degrees; speed_mps: ≥ 0.
void wind_rose_add(wind_rose_t *rose, double direction_deg, double speed_mps);

// Pairs each speed with the nearest direction reading within
// WIND_ROSE_PAIR_TOLERANCE_S, and bins the pairs into a fresh rose.
// directions/speeds: ascending by time (counts may be 0).
// out: filled in; must not be NULL.
void wind_rose_from_series(const sensecap_history_point_t *directions, size_t direction_count,
                           const sensecap_history_point_t *speeds, size_t speed_count, wind_rose_t *out);

// The sector the wind came from most often.
// Returns: its index [0, 16), or -1 if every reading was calm (or none).
int wind_rose_prevailing_sector(const wind_rose_t *rose);
