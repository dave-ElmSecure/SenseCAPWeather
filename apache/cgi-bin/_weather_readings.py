#!/usr/bin/env python3
"""Shared "latest reading" and "history" fetch + formatting logic for the
human-readable weather pages (current_weather_txt.py, current_weather.py)
and the history-chart endpoint (weather_history.py).

Handles calling SenseCAP, turning its JSON into flat reading lists, and
unit conversions/display formatting that are specific to a human reader (as
opposed to the raw-JSON passthrough endpoints, which forward SenseCAP's
original units untouched).
"""
import datetime
import json
import time
from zoneinfo import ZoneInfo

import _common as common
from _measurements import MEASUREMENT_LABELS, sort_key


def format_time(iso_time, tz_name):
    """Format an ISO-8601 timestamp as a human-readable local date/time string.

    Args:
        iso_time: ISO-8601 timestamp string (optionally "Z"-suffixed), or
            anything that fails to parse (None, malformed string) — handled
            gracefully.
        tz_name: IANA timezone name (e.g. "America/Los_Angeles") to convert
            into; falls back to UTC if the name is invalid/unknown.

    Returns:
        A string like "Jan 1, 2024 13:45:00 PST", or `iso_time` itself (or
        "an unknown time" if it's falsy) when parsing fails.
    """
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return iso_time or "an unknown time"
    try:
        local_dt = dt.astimezone(ZoneInfo(tz_name))
    except Exception:  # unknown tz name; fall back to UTC rather than failing the page
        local_dt = dt.astimezone(datetime.timezone.utc)
    # %-d (no-pad day) is a glibc/BSD strftime extension the Windows CRT
    # rejects outright with "Invalid format string"; interpolating the day
    # ourselves keeps the output byte-identical on every platform.
    return local_dt.strftime(f"%b {local_dt.day}, %Y %H:%M:%S %Z")


def parse_iso_to_epoch_ms(iso_time):
    """Parse an ISO-8601 timestamp (optionally "Z"-suffixed) to epoch milliseconds.

    Args:
        iso_time: ISO-8601 timestamp string, or anything that fails to
            parse (None, malformed string, non-string) — handled
            gracefully.

    Returns:
        Epoch time in whole milliseconds (int), or None if `iso_time`
        couldn't be parsed.
    """
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None
    return round(dt.timestamp() * 1000)


def format_value(value):
    """Format a raw measurement value for display.

    Args:
        value: the raw value to format; typically a float, int, or string
            as returned by SenseCAP.

    Returns:
        `value` formatted with Python's general float format (`%g`,
        trimming insignificant trailing zeros) if it's a float, otherwise
        its plain `str()` form.
    """
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def as_float(value):
    """Best-effort coercion of a raw measurement value to a float.

    Args:
        value: value to coerce; may already be numeric, a numeric string,
            None, or something uncoercible.

    Returns:
        `value` as a float, or None if it can't be coerced.
    """
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --- Raw unit converters (single source of truth for the conversion math) ---


def celsius_to_fahrenheit(value):
    """Convert a Celsius temperature to Fahrenheit.

    Args:
        value: temperature in degrees Celsius; coerced via `as_float`.

    Returns:
        The Fahrenheit value rounded to 1 decimal place, or None if `value`
        isn't numeric.
    """
    celsius = as_float(value)
    return None if celsius is None else round(celsius * 9 / 5 + 32, 1)


def fahrenheit_to_celsius(value):
    """Convert a Fahrenheit temperature to Celsius — the inverse of
    `celsius_to_fahrenheit`. Used by `_forecast.py` to normalize NWS's
    forecast temperatures (reported in °F) into this module's canonical
    Celsius before running them through `TEMPERATURE_CONVERTERS`, the same
    way SenseCAP's own (already-Celsius) readings do.

    Args:
        value: temperature in degrees Fahrenheit; coerced via `as_float`.

    Returns:
        The Celsius value rounded to 1 decimal place, or None if `value`
        isn't numeric.
    """
    fahrenheit = as_float(value)
    return None if fahrenheit is None else round((fahrenheit - 32) * 5 / 9, 1)


def pascals_to_inhg(value):
    """Convert a pressure reading from pascals to inches of mercury.

    Args:
        value: pressure in pascals (Pa); coerced via `as_float`.

    Returns:
        The inHg value rounded to 2 decimal places, or None if `value`
        isn't numeric. Same conversion factor as
        daemons/publishers/weather_underground/src/unit_conversion.py's
        `pascals_to_inhg` (independent reimplementation, same reasoning as
        that module's docstring gives for not sharing code with this one).
    """
    pascals = as_float(value)
    return None if pascals is None else round(pascals * 0.0002953, 2)


def pascals_to_mmhg(value):
    """Convert a pressure reading from pascals to millimeters of mercury.

    Args:
        value: pressure in pascals (Pa); coerced via `as_float`.

    Returns:
        The mmHg value rounded to 1 decimal place, or None if `value` isn't
        numeric.
    """
    pascals = as_float(value)
    return None if pascals is None else round(pascals / 133.322, 1)


def pascals_to_hpa(value):
    """Convert a pressure reading from pascals to hectopascals.

    Args:
        value: pressure in pascals (Pa); coerced via `as_float`.

    Returns:
        The hPa value rounded to 1 decimal place, or None if `value` isn't
        numeric.
    """
    pascals = as_float(value)
    return None if pascals is None else round(pascals / 100, 1)


def mps_to_knots(value):
    """Convert a speed reading from meters/second to knots.

    Args:
        value: speed in meters per second (m/s); coerced via `as_float`.

    Returns:
        The knots value rounded to 1 decimal place, or None if `value`
        isn't numeric.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * 1.943844, 1)


def mps_to_mph(value):
    """Convert a speed reading from meters/second to miles/hour.

    Args:
        value: speed in meters per second (m/s); coerced via `as_float`.

    Returns:
        The mph value rounded to 1 decimal place, or None if `value` isn't
        numeric.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * 2.236936, 1)


def mps_to_kph(value):
    """Convert a speed reading from meters/second to kilometers/hour.

    Args:
        value: speed in meters per second (m/s); coerced via `as_float`.

    Returns:
        The km/h value rounded to 1 decimal place, or None if `value`
        isn't numeric.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * 3.6, 1)


# One smoot, in meters — the height of Oliver R. Smoot, used since 1958 to
# mark off Cambridge, Massachusetts's Harvard Bridge in 5'7" increments
# (https://en.wikipedia.org/wiki/Smoot).
_SMOOT_METERS = 1.7018
# One fortnight, in seconds (14 days).
_FORTNIGHT_SECONDS = 14 * 24 * 3600


def mps_to_smoots_per_fortnight(value):
    """Convert a speed reading from meters/second to smoots/fortnight, a
    deliberately whimsical unit choice (see `_SMOOT_METERS`) offered
    alongside the serious wind-speed units above by request.

    Args:
        value: speed in meters per second (m/s); coerced via `as_float`.

    Returns:
        The smoots/fortnight value rounded to the nearest whole smoot
        (at this unit's scale — a light breeze already runs well into the
        millions — a fractional smoot carries no meaningful precision), or
        None if `value` isn't numeric.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * _FORTNIGHT_SECONDS / _SMOOT_METERS)


def mph_to_mps(value):
    """Convert a speed reading from miles/hour to meters/second — the
    inverse of `mps_to_mph`. Used by `_forecast.py` to normalize the
    numbers parsed out of NWS's wind-speed/gust text (reported in mph)
    into this module's canonical m/s before running them through
    `SPEED_CONVERTERS`, the same way SenseCAP's own (already-m/s) readings
    do.

    Args:
        value: speed in miles per hour; coerced via `as_float`.

    Returns:
        The m/s value (unrounded — an intermediate step, not a final
        display value; whatever `SPEED_CONVERTERS` converts it to next
        does the actual display-rounding), or None if `value` isn't
        numeric.
    """
    mph = as_float(value)
    return None if mph is None else mph / 2.236936


# --- "Latest reading" display strings (current_weather / current_weather_txt) ---

# Per-category converters: unit choice -> (convert_fn, display_unit_suffix).
# `convert_fn` takes the raw SenseCAP value and returns the value in that
# unit, or None if it can't be converted. Mirrors
# ios/macos/watchos/WeatherStation/Formatting/UnitPreferences.swift's
# TemperatureUnit/PressureUnit/SpeedUnit enums exactly (same option sets,
# same conversion math) — `_unit_preferences.py` reads which one is
# currently selected (from a browser cookie) into a dict of category ->
# choice, passed as `units` below.
TEMPERATURE_CONVERTERS = {
    "celsius": (as_float, "°C"),  # SenseCAP's own raw unit — pass-through
    "fahrenheit": (celsius_to_fahrenheit, "°F"),
}
PRESSURE_CONVERTERS = {
    "inHg": (pascals_to_inhg, "inHg"),
    "mmHg": (pascals_to_mmhg, "mmHg"),
    "hPa": (pascals_to_hpa, "hPa"),
}
SPEED_CONVERTERS = {
    "metersPerSecond": (as_float, "m/s"),  # SenseCAP's own raw unit — pass-through
    "knots": (mps_to_knots, "kn"),
    "mph": (mps_to_mph, "mph"),
    "kph": (mps_to_kph, "km/h"),
    "smootsPerFortnight": (mps_to_smoots_per_fortnight, "s/f"),
}

# measurement_id -> (units-dict key, that category's converters above).
# Anything not listed here has no unit preference — format_reading()/
# convert_value() fall back to "<value> <unit>" (SenseCAP's raw unit)
# for it.
MEASUREMENT_UNIT_CATEGORY = {
    "4097": ("temperature", TEMPERATURE_CONVERTERS),  # Air Temperature
    "4101": ("pressure", PRESSURE_CONVERTERS),  # Barometric Pressure
    "4105": ("speed", SPEED_CONVERTERS),  # Wind Speed
    "4191": ("speed", SPEED_CONVERTERS),  # Peak Wind Gust
}


def _category_converter(measurement_id, units):
    """Looks up the (convert_fn, display_unit) for one measurement, per `units`.

    Args:
        measurement_id: SenseCAP measurement_id string.
        units: dict of category -> chosen unit string, as returned by
            `_unit_preferences.current_units()`.

    Returns:
        `(convert_fn, display_unit)` for `measurement_id`'s category and
        chosen unit, or None if `measurement_id` has no registered
        category, or `units` names a choice that category doesn't
        recognize (defensive — `_unit_preferences.current_units()` already
        validates, but a caller could pass a raw dict of its own).
    """
    category = MEASUREMENT_UNIT_CATEGORY.get(measurement_id)
    if not category:
        return None
    category_key, converters = category
    return converters.get(units.get(category_key))


def format_reading(measurement_id, value, unit, units):
    """Format one reading's value for human display, in the caller's chosen unit.

    Args:
        measurement_id: SenseCAP measurement_id string identifying the
            reading type; looked up in `MEASUREMENT_UNIT_CATEGORY`.
        value: the raw measurement value.
        unit: SenseCAP's own unit string for this measurement, used as a
            fallback display when there's no registered category or the
            conversion fails.
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`).

    Returns:
        e.g. "69.8 °F" (or "21.0 °C", depending on `units`), or
        "<value> <unit>" via `format_value` if `measurement_id` has no
        registered category or `value` isn't numeric.
    """
    converter = _category_converter(measurement_id, units)
    if not converter:
        return f"{format_value(value)} {unit}".rstrip()
    convert_fn, suffix = converter
    converted = convert_fn(value)
    if converted is None:
        return f"{format_value(value)} {unit}".rstrip()
    return f"{format_value(converted)} {suffix}"


# --- History chart (weather_history.py) — single numeric value + unit, not a
# combined display string, since a chart plots one y-axis. ---


def convert_value(measurement_id, value, fallback_unit, units):
    """Convert one chart data point's value to its display unit, if applicable.

    Args:
        measurement_id: SenseCAP measurement_id string identifying the
            reading type; looked up in `MEASUREMENT_UNIT_CATEGORY`.
        value: the raw measurement value to convert.
        fallback_unit: unit string to report when `measurement_id` has no
            registered category (i.e. `value` is used as-is, just coerced
            to float).
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`).

    Returns:
        A `(converted_value, unit)` tuple. `converted_value` is the
        converter's output (falling back to `as_float(value)` if the
        converter itself returns None, e.g. for an unparseable raw value),
        or plain `as_float(value)` when there's no registered category for
        this measurement.
    """
    converter = _category_converter(measurement_id, units)
    if not converter:
        return as_float(value), fallback_unit
    convert_fn, unit = converter
    converted = convert_fn(value)
    return (converted if converted is not None else as_float(value)), unit


def fetch_current_readings(config, device_eui, units):
    """Fetches+parses the latest telemetry for device_eui.

    Args:
        config: dict of settings loaded from config.ini, forwarded to
            `common.fetch_sensecap_cached`.
        device_eui: the SenseCAP device EUI to fetch readings for.
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`), used to format each
            reading's `display` string.

    Returns:
        A `(readings, error_message, http_status)` tuple. On success,
        error_message is None and readings is a list of dicts:
            {measurement_id, label, unit, value (raw), display (formatted), time}
        sorted into the app's preferred display order (see
        `_measurements.sort_key`). On failure, readings is [] and
        error_message explains why; http_status is the status the caller
        should respond with.
    """
    status, body = common.fetch_sensecap_cached("view_latest_telemetry_data", {"device_eui": device_eui}, config)
    if status != 200:
        return [], f"SenseCAP returned HTTP {status}", status

    payload = json.loads(body)
    if str(payload.get("code")) != "0":
        return [], payload.get("msg") or "SenseCAP returned an error", 200

    readings = []
    for channel in payload.get("data", []):
        for point in channel.get("points", []):
            measurement_id = str(point.get("measurement_id"))
            label, unit = MEASUREMENT_LABELS.get(measurement_id, (f"Measurement {measurement_id}", ""))
            value = point.get("measurement_value")
            readings.append(
                {
                    "measurement_id": measurement_id,
                    "label": label,
                    "unit": unit,
                    "value": value,
                    "display": format_reading(measurement_id, value, unit, units),
                    "time": point.get("time"),
                }
            )
    readings.sort(key=lambda r: sort_key(r["measurement_id"]))
    return readings, None, 200


def latest_time(readings):
    """Find the most recent reading timestamp in a list of readings.

    Args:
        readings: list of reading dicts as produced by
            `fetch_current_readings` (each with a "time" key).

    Returns:
        The lexicographically (== chronologically, for ISO-8601 strings)
        greatest non-empty "time" value, or None if `readings` is empty or
        none have a time.
    """
    return max((r["time"] for r in readings if r["time"]), default=None)


# range key -> (span in milliseconds, SenseCAP `limit` cap). The cap is a
# safety valve for dense sampling (e.g. one reading every ~5 min over 30 days
# is ~8,600 points) — if a device has more history than the cap covers,
# SenseCAP returns only the most recent `limit` points within the window.
# Valid keys are exactly "24h", "7d", "30d" — anything else is rejected by
# fetch_history() below.
HISTORY_RANGES = {
    "24h": (24 * 3600 * 1000, 600),
    "7d": (7 * 24 * 3600 * 1000, 3000),
    "30d": (30 * 24 * 3600 * 1000, 6000),
}


def fetch_history(config, device_eui, measurement_id, range_key, units):
    """Fetches list_telemetry_data for one measurement over a preset range.

    Args:
        config: dict of settings loaded from config.ini, forwarded to
            `common.fetch_sensecap`.
        device_eui: the SenseCAP device EUI to fetch history for.
        measurement_id: SenseCAP measurement_id string identifying which
            sensor reading to chart.
        range_key: preset lookback window; must be one of the keys in
            `HISTORY_RANGES` ("24h", "7d", "30d").
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`), used to convert each
            point's value.

    Returns:
        {"label", "unit", "points": [[epoch_ms, converted_value], ...]}
        (ascending time), with values converted to their display unit via
        `convert_value()`/`MEASUREMENT_UNIT_CATEGORY` where one exists.

    Raises:
        common.ApiError: status 400 if `range_key` isn't a recognized
            preset, or any error `common.fetch_sensecap` raises/reports
            (non-200 status, SenseCAP application-level error).
    """
    window = HISTORY_RANGES.get(range_key)
    if not window:
        raise common.ApiError(400, f"Invalid range '{range_key}' (expected one of: {', '.join(HISTORY_RANGES)})")
    span_ms, limit = window
    now_ms = round(time.time() * 1000)

    query = {
        "device_eui": device_eui,
        "measurement_id": measurement_id,
        "time_start": now_ms - span_ms,
        "time_end": now_ms,
        "limit": limit,
    }
    status, body = common.fetch_sensecap("list_telemetry_data", query, config)
    if status != 200:
        raise common.ApiError(status, f"SenseCAP returned HTTP {status}")

    payload = json.loads(body)
    if str(payload.get("code")) != "0":
        raise common.ApiError(502, payload.get("msg") or "SenseCAP returned an error")

    # Shape: data.list = [ [[channel_index, measurement_id], ...], [[[value, iso_time], ...], ...] ]
    # — one values-array per metadata entry, aligned by index.
    raw_list = payload.get("data", {}).get("list") or [[], []]
    series_lists = raw_list[1] if len(raw_list) > 1 else []

    label, fallback_unit = MEASUREMENT_LABELS.get(measurement_id, (f"Measurement {measurement_id}", ""))
    # The display unit is fixed for the whole response (it depends only on
    # measurement_id/units, not any individual point's value) — computed
    # once via a dummy conversion rather than inside the loop below, so an
    # empty `series_lists` still reports the correct unit rather than
    # falling back to SenseCAP's raw one.
    _, unit = convert_value(measurement_id, 0, fallback_unit, units)

    points = []
    for series in series_lists:
        for value, iso_time in series:
            ts = parse_iso_to_epoch_ms(iso_time)
            converted, _ = convert_value(measurement_id, value, fallback_unit, units)
            if ts is None or converted is None:
                continue
            points.append([ts, converted])
    points.sort(key=lambda p: p[0])

    return {"label": label, "unit": unit, "points": points}
