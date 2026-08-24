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
    return local_dt.strftime("%b %-d, %Y %H:%M:%S %Z")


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


# --- "Latest reading" display strings (current_weather / current_weather_txt) ---


def format_temperature_c(value, unit):
    """Build the combined "°C / °F" display string for a Celsius reading.

    Args:
        value: raw temperature value in degrees Celsius.
        unit: SenseCAP's own unit string, used only as a fallback display
            when `value` can't be parsed as a number.

    Returns:
        e.g. "21.0 °C / 69.8 °F", or "<value> <unit>" (via `format_value`)
        if `value` isn't numeric.
    """
    celsius = as_float(value)
    fahrenheit = celsius_to_fahrenheit(value)
    if celsius is None or fahrenheit is None:
        return f"{format_value(value)} {unit}".rstrip()
    return f"{format_value(round(celsius, 1))} °C / {format_value(fahrenheit)} °F"


def format_pressure_pa_as_inhg(value, unit):
    """Build the display string for a pressure reading, converted to inHg.

    Args:
        value: raw pressure value in pascals.
        unit: SenseCAP's own unit string, used only as a fallback display
            when `value` can't be parsed as a number.

    Returns:
        e.g. "29.92 inHg", or "<value> <unit>" (via `format_value`) if
        `value` isn't numeric.
    """
    inhg = pascals_to_inhg(value)
    if inhg is None:
        return f"{format_value(value)} {unit}".rstrip()
    return f"{format_value(inhg)} inHg"


def format_speed_ms_as_knots(value, unit):
    """Build the display string for a speed reading, converted to knots.

    Args:
        value: raw speed value in meters per second.
        unit: SenseCAP's own unit string, used only as a fallback display
            when `value` can't be parsed as a number.

    Returns:
        e.g. "5.2 kn", or "<value> <unit>" (via `format_value`) if `value`
        isn't numeric.
    """
    knots = mps_to_knots(value)
    if knots is None:
        return f"{format_value(value)} {unit}".rstrip()
    return f"{format_value(knots)} kn"


# Per-measurement display overrides: measurement_id -> (raw_value, unit) -> display string.
# Anything not listed here falls back to "<value> <unit>".
MEASUREMENT_FORMATTERS = {
    "4097": format_temperature_c,  # Air Temperature: show both C and F
    "4101": format_pressure_pa_as_inhg,  # Barometric Pressure: Pa -> inHg
    "4105": format_speed_ms_as_knots,  # Wind Speed: m/s -> knots
    "4191": format_speed_ms_as_knots,  # Peak Wind Gust: m/s -> knots
}


def format_reading(measurement_id, value, unit):
    """Format one reading's value for human display, applying any per-measurement override.

    Args:
        measurement_id: SenseCAP measurement_id string identifying the
            reading type; looked up in `MEASUREMENT_FORMATTERS`.
        value: the raw measurement value.
        unit: SenseCAP's own unit string for this measurement.

    Returns:
        The formatted display string from the measurement's override
        formatter (see `MEASUREMENT_FORMATTERS`) if one exists, otherwise
        "<value> <unit>" via `format_value`.
    """
    formatter = MEASUREMENT_FORMATTERS.get(measurement_id)
    if formatter:
        return formatter(value, unit)
    return f"{format_value(value)} {unit}".rstrip()


# --- History chart (weather_history.py) — single numeric value + unit, not a
# combined display string, since a chart plots one y-axis. ---
# measurement_id -> (convert_fn, display_unit); each convert_fn takes the
# raw SenseCAP value and returns the value in `display_unit`, or None if it
# can't be converted. Anything not listed here is passed through unconverted
# via convert_value() below.
MEASUREMENT_VALUE_CONVERTERS = {
    "4097": (celsius_to_fahrenheit, "°F"),
    "4101": (pascals_to_inhg, "inHg"),
    "4105": (mps_to_knots, "kn"),
    "4191": (mps_to_knots, "kn"),
}


def convert_value(measurement_id, value, fallback_unit):
    """Convert one chart data point's value to its display unit, if applicable.

    Args:
        measurement_id: SenseCAP measurement_id string identifying the
            reading type; looked up in `MEASUREMENT_VALUE_CONVERTERS`.
        value: the raw measurement value to convert.
        fallback_unit: unit string to report when `measurement_id` has no
            registered converter (i.e. `value` is used as-is, just coerced
            to float).

    Returns:
        A `(converted_value, unit)` tuple. `converted_value` is the
        converter's output (falling back to `as_float(value)` if the
        converter itself returns None, e.g. for an unparseable raw value),
        or plain `as_float(value)` when there's no registered converter for
        this measurement.
    """
    converter = MEASUREMENT_VALUE_CONVERTERS.get(measurement_id)
    if not converter:
        return as_float(value), fallback_unit
    convert_fn, unit = converter
    converted = convert_fn(value)
    return (converted if converted is not None else as_float(value)), unit


def fetch_current_readings(config, device_eui):
    """Fetches+parses the latest telemetry for device_eui.

    Args:
        config: dict of settings loaded from config.ini, forwarded to
            `common.fetch_sensecap_cached`.
        device_eui: the SenseCAP device EUI to fetch readings for.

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
                    "display": format_reading(measurement_id, value, unit),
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


def fetch_history(config, device_eui, measurement_id, range_key):
    """Fetches list_telemetry_data for one measurement over a preset range.

    Args:
        config: dict of settings loaded from config.ini, forwarded to
            `common.fetch_sensecap`.
        device_eui: the SenseCAP device EUI to fetch history for.
        measurement_id: SenseCAP measurement_id string identifying which
            sensor reading to chart.
        range_key: preset lookback window; must be one of the keys in
            `HISTORY_RANGES` ("24h", "7d", "30d").

    Returns:
        {"label", "unit", "points": [[epoch_ms, converted_value], ...]}
        (ascending time), with values converted to their display unit via
        `MEASUREMENT_VALUE_CONVERTERS` where one exists.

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
    converter = MEASUREMENT_VALUE_CONVERTERS.get(measurement_id)
    convert_fn = converter[0] if converter else as_float
    unit = converter[1] if converter else fallback_unit

    points = []
    for series in series_lists:
        for value, iso_time in series:
            ts = parse_iso_to_epoch_ms(iso_time)
            converted = convert_fn(value)
            if ts is None or converted is None:
                continue
            points.append([ts, converted])
    points.sort(key=lambda p: p[0])

    return {"label": label, "unit": unit, "points": points}
