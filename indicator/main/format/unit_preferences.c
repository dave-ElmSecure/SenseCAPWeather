#include "unit_preferences.h"

#include <string.h>
#include "unit_conversion.h"

// The live, in-memory copy of the user's unit choices — the single
// source of truth every tile/chart read reads from between boot and the
// next unit_preferences_set() call. Zero-initialized (all fields 0,
// i.e. UNIT_TEMPERATURE_CELSIUS/UNIT_PRESSURE_INHG/UNIT_SPEED_MPS) until
// unit_preferences_init() overwrites it with the loaded/default
// preferences; updated thereafter only by unit_preferences_set().
static unit_preferences_t s_preferences;

// See unit_preferences.h for this function's full argument/return-value
// contract.
void unit_preferences_init(void)
{
    unit_preferences_store_load(&s_preferences);
}

// See unit_preferences.h for this function's full argument/return-value
// contract.
unit_preferences_t unit_preferences_get(void)
{
    return s_preferences;
}

// See unit_preferences.h for this function's full argument/return-value
// contract.
void unit_preferences_set(const unit_preferences_t *prefs)
{
    s_preferences = *prefs;
    unit_preferences_store_save(&s_preferences);
}

// Short display symbol for a temperature unit — mirrors
// TemperatureUnit.symbol in ios/SenseCAP_Weather/Formatting/UnitPreferences.swift.
// unit: the unit to look up; any unit_temperature_t value. An
// unrecognized value (shouldn't happen — every value of this enum is
// handled) falls back to the Celsius symbol via the switch's default
// case.
// Returns: a non-NULL, NUL-terminated static string constant.
static const char *temperature_symbol(unit_temperature_t unit)
{
    switch (unit) {
    case UNIT_TEMPERATURE_FAHRENHEIT: return "\xC2\xB0" "F";
    case UNIT_TEMPERATURE_CELSIUS:
    default: return "\xC2\xB0" "C";
    }
}

// Short display symbol for a pressure unit — mirrors PressureUnit.symbol
// in UnitPreferences.swift.
// unit: the unit to look up; any unit_pressure_t value. An unrecognized
// value falls back to the inHg symbol via the switch's default case.
// Returns: a non-NULL, NUL-terminated static string constant.
static const char *pressure_symbol(unit_pressure_t unit)
{
    switch (unit) {
    case UNIT_PRESSURE_MMHG: return "mmHg";
    case UNIT_PRESSURE_HPA: return "hPa";
    case UNIT_PRESSURE_INHG:
    default: return "inHg";
    }
}

// Short display symbol for a wind speed unit — mirrors SpeedUnit.symbol
// in UnitPreferences.swift.
// unit: the unit to look up; any unit_speed_t value. An unrecognized
// value falls back to the m/s symbol via the switch's default case.
// Returns: a non-NULL, NUL-terminated static string constant.
static const char *speed_symbol(unit_speed_t unit)
{
    switch (unit) {
    case UNIT_SPEED_KNOTS: return "kn";
    case UNIT_SPEED_MPH: return "mph";
    case UNIT_SPEED_KPH: return "km/h";
    case UNIT_SPEED_SMOOTS_PER_FORTNIGHT: return "s/f";
    case UNIT_SPEED_MPS:
    default: return "m/s";
    }
}

// See unit_preferences.h for this function's full argument/return-value
// contract.
void unit_preferences_apply(const char *measurement_id, double raw_value, const char *fallback_unit,
                             double *out_value, const char **out_unit)
{
    // "indoor_temp" (ui/tile.h's ONBOARD_SENSOR_TEMPERATURE sentinel —
    // see sensor/onboard_sensor.h) shares Air Temperature's own
    // Fahrenheit/Celsius preference rather than getting a separate
    // Settings option: it's the same physical quantity (temperature),
    // and this app's Settings page already only offers one Temperature
    // choice for everything it displays (see ui/settings_screen.c) —
    // adding a second, indoor-only unit choice would be a distinction
    // this app's UI has no way to expose without restructuring that
    // page for a feature nobody asked for.
    if (strcmp(measurement_id, "4097") == 0 || strcmp(measurement_id, "indoor_temp") == 0) { // Air Temperature
        *out_value = s_preferences.temperature == UNIT_TEMPERATURE_FAHRENHEIT
                         ? uc_celsius_to_fahrenheit(raw_value)
                         : raw_value;
        *out_unit = temperature_symbol(s_preferences.temperature);
    } else if (strcmp(measurement_id, "4101") == 0) { // Barometric Pressure
        switch (s_preferences.pressure) {
        case UNIT_PRESSURE_MMHG: *out_value = uc_pascals_to_mmhg(raw_value); break;
        case UNIT_PRESSURE_HPA: *out_value = uc_pascals_to_hpa(raw_value); break;
        case UNIT_PRESSURE_INHG:
        default: *out_value = uc_pascals_to_inhg(raw_value); break;
        }
        *out_unit = pressure_symbol(s_preferences.pressure);
    } else if (strcmp(measurement_id, "4105") == 0 || strcmp(measurement_id, "4191") == 0) { // Wind Speed / Peak Wind Gust
        switch (s_preferences.speed) {
        case UNIT_SPEED_KNOTS: *out_value = uc_mps_to_knots(raw_value); break;
        case UNIT_SPEED_MPH: *out_value = uc_mps_to_mph(raw_value); break;
        case UNIT_SPEED_KPH: *out_value = uc_mps_to_kph(raw_value); break;
        case UNIT_SPEED_SMOOTS_PER_FORTNIGHT: *out_value = uc_mps_to_smoots_per_fortnight(raw_value); break;
        case UNIT_SPEED_MPS:
        default: *out_value = raw_value; break;
        }
        *out_unit = speed_symbol(s_preferences.speed);
    } else {
        *out_value = raw_value;
        *out_unit = fallback_unit;
    }
}
