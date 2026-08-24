#include "measurement.h"

#include <limits.h>
#include <stdio.h>
#include <string.h>
#include "lvgl.h"

// Mirrors MeasurementInfo.all in
// ios/WeatherStation/Models/Measurement.swift exactly (same ids, labels,
// units) — keep these two tables in sync by hand if either changes; there
// is deliberately no shared source between the Swift and C copies, same
// as every other platform pair in this repo (see root CLAUDE.md's
// "Architecture").
static const measurement_info_t kKnownMeasurements[] = {
    {"4097", "Air Temperature", "\xc2\xb0" "C"},
    {"4098", "Air Humidity", "%"},
    {"4099", "Light Intensity", "Lux"},
    {"4100", "CO2", "ppm"},
    {"4101", "Barometric Pressure", "Pa"},
    {"4102", "Soil Temperature", "\xc2\xb0" "C"},
    {"4103", "Soil Moisture", "%"},
    {"4104", "Wind Direction", "\xc2\xb0"},
    {"4105", "Wind Speed", "m/s"},
    {"4113", "Rainfall (hourly)", "mm/hour"},
    {"4124", "Water Temperature", "\xc2\xb0" "C"},
    {"4190", "UV Index", ""},
    {"4191", "Peak Wind Gust", "m/s"},
    {"4202", "Dew Point Temperature", "\xc2\xb0" "C"},
    {"4203", "Temperature", "\xc2\xb0" "C"},
    {"4213", "Rain Accumulation", "mm"},
};
#define KNOWN_MEASUREMENT_COUNT (sizeof(kKnownMeasurements) / sizeof(kKnownMeasurements[0]))

// Mirrors MeasurementInfo.priority exactly (tile display order).
static const char *kPriorityOrder[] = {
    "4097", "4098", "4101", "4105", "4104", "4191",
    "4113", "4213", "4099", "4190", "4100", "4202",
};
#define PRIORITY_COUNT (sizeof(kPriorityOrder) / sizeof(kPriorityOrder[0]))

const measurement_info_t *measurement_info_for(const char *measurement_id)
{
    for (size_t i = 0; i < KNOWN_MEASUREMENT_COUNT; i++) {
        if (strcmp(kKnownMeasurements[i].measurement_id, measurement_id) == 0) {
            return &kKnownMeasurements[i];
        }
    }

    // Generic fallback for anything SenseCAP reports that isn't in the
    // table above — mirrors MeasurementInfo.info(for:)'s default case.
    // Scratch buffer is thread-local since this function is called from
    // both the polling task and the UI task.
    static _Thread_local measurement_info_t fallback;
    static _Thread_local char fallback_label[48];
    snprintf(fallback_label, sizeof(fallback_label), "Measurement %s", measurement_id);
    fallback.measurement_id = measurement_id;
    fallback.label = fallback_label;
    fallback.unit = "";
    return &fallback;
}

int measurement_priority_rank(const char *measurement_id)
{
    for (size_t i = 0; i < PRIORITY_COUNT; i++) {
        if (strcmp(kPriorityOrder[i], measurement_id) == 0) {
            return (int)i;
        }
    }
    return INT_MAX;
}

const char *measurement_lv_symbol(const char *measurement_id)
{
    // Best-effort mapping onto LVGL's built-in symbol set (much smaller
    // than SF Symbols) — a close-enough visual match per tile, not a
    // literal translation of Measurement.swift's systemImage choices.
    if (strcmp(measurement_id, "4097") == 0 || strcmp(measurement_id, "4102") == 0 ||
        strcmp(measurement_id, "4124") == 0 || strcmp(measurement_id, "4202") == 0 ||
        strcmp(measurement_id, "4203") == 0) {
        return LV_SYMBOL_CHARGE; // no built-in thermometer glyph; closest available
    }
    if (strcmp(measurement_id, "4098") == 0 || strcmp(measurement_id, "4103") == 0) {
        return LV_SYMBOL_TINT;
    }
    if (strcmp(measurement_id, "4099") == 0) {
        return LV_SYMBOL_EYE_OPEN;
    }
    if (strcmp(measurement_id, "4100") == 0) {
        return LV_SYMBOL_WARNING;
    }
    if (strcmp(measurement_id, "4101") == 0) {
        return LV_SYMBOL_LIST;
    }
    if (strcmp(measurement_id, "4104") == 0) {
        return LV_SYMBOL_UP;
    }
    if (strcmp(measurement_id, "4105") == 0 || strcmp(measurement_id, "4191") == 0) {
        return LV_SYMBOL_REFRESH;
    }
    if (strcmp(measurement_id, "4113") == 0 || strcmp(measurement_id, "4213") == 0) {
        return LV_SYMBOL_TINT;
    }
    if (strcmp(measurement_id, "4190") == 0) {
        return LV_SYMBOL_WARNING;
    }
    return LV_SYMBOL_LIST;
}
