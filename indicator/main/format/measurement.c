#include "measurement.h"

#include <limits.h>
#include <stdio.h>
#include <string.h>
#include "lvgl.h"
#include "format/i18n.h"

// Every measurement_id this app knows a specific label/unit for — mirrors
// MeasurementInfo.all in ios/SenseCAP_Weather/Models/Measurement.swift
// exactly (same ids, labels, units) — keep these two tables in sync by
// hand if either changes; there is deliberately no shared source between
// the Swift and C copies, same as every other platform pair in this repo
// (see root CLAUDE.md's "Architecture"). Valid indices: 0 ..
// KNOWN_MEASUREMENT_COUNT - 1. Order here has no display significance —
// see kPriorityOrder below for that. One deliberate difference: "4113"
// is "mm" here, not "mm/hour", because the longer unit was cut off on
// the left edge of the history chart's y-axis on this 480 px screen.
static const measurement_info_t kKnownMeasurements[] = {
    {"4097", "Temperature", "\xc2\xb0" "C"},
    {"4098", "Humidity", "%"},
    {"4099", "Light Intensity", "Lux"},
    {"4100", "CO2", "ppm"},
    {"4101", "Barometric Pressure", "Pa"},
    {"4102", "Soil Temperature", "\xc2\xb0" "C"},
    {"4103", "Soil Moisture", "%"},
    {"4104", "Wind Direction", "\xc2\xb0"},
    {"4105", "Wind Speed", "m/s"},
    {"4113", "Rainfall (hourly)", "mm"},
    {"4124", "Water Temperature", "\xc2\xb0" "C"},
    {"4190", "UV Index", ""},
    {"4191", "Peak Wind Gust", "m/s"},
    {"4202", "Dew Point Temperature", "\xc2\xb0" "C"},
    {"4203", "Temperature", "\xc2\xb0" "C"},
    // Displayed as a rolling 24-hour total, not SenseCAP's own
    // since-last-reset figure (app_main.c substitutes the value via
    // format/rain_accumulation.h's rain_rolling_total()), so the label
    // says so — matching the other platforms' "Rain (Last 24h)".
    {"4213", "Rain (Last 24h)", "mm"},
};
// Number of entries in kKnownMeasurements. Always exactly 16 for the
// table above (recomputed at compile time via sizeof, so it can never
// drift out of sync if entries are added/removed). Valid loop bound:
// used as the exclusive upper limit when scanning kKnownMeasurements.
#define KNOWN_MEASUREMENT_COUNT (sizeof(kKnownMeasurements) / sizeof(kKnownMeasurements[0]))

// Tile display order, most-important first — mirrors MeasurementInfo.priority
// exactly. Each entry is a SenseCAP measurement_id string; its position
// in this array (0-based) is the value measurement_priority_rank()
// returns for it. measurement_ids not listed here are unranked (see
// measurement_priority_rank()'s INT_MAX fallback).
static const char *kPriorityOrder[] = {
    "4097", "4113", "4105", "4213", "4191", "4098",
    "4101", "4104", "4099", "4190", "4100", "4202",
};
// Number of entries in kPriorityOrder. Always exactly 12 for the list
// above (recomputed at compile time via sizeof). Valid loop bound: used
// as the exclusive upper limit when scanning kPriorityOrder, and is also
// the smallest rank value INT_MAX exceeds (any real index is < this).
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
    // both the polling task and the UI task; each task gets its own
    // fallback/fallback_label pair, so concurrent callers on different
    // tasks never clobber each other's result (only two same-task calls
    // in a row can do that — see the doc comment in the header).
    static _Thread_local measurement_info_t fallback;
    static _Thread_local char fallback_label[48]; // holds "Measurement " + measurement_id, truncated if longer than 47 chars total
    snprintf(fallback_label, sizeof(fallback_label), tr("Measurement %s"), measurement_id);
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
