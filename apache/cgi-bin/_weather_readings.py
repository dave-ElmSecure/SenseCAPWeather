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
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None
    return round(dt.timestamp() * 1000)


def format_value(value):
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --- Raw unit converters (single source of truth for the conversion math) ---


def celsius_to_fahrenheit(value):
    celsius = as_float(value)
    return None if celsius is None else round(celsius * 9 / 5 + 32, 1)


def pascals_to_mmhg(value):
    pascals = as_float(value)
    return None if pascals is None else round(pascals / 133.322, 1)


def mps_to_knots(value):
    mps = as_float(value)
    return None if mps is None else round(mps * 1.943844, 1)


# --- "Latest reading" display strings (current_weather / current_weather_txt) ---


def format_temperature_c(value, unit):
    celsius = as_float(value)
    fahrenheit = celsius_to_fahrenheit(value)
    if celsius is None or fahrenheit is None:
        return f"{format_value(value)} {unit}".rstrip()
    return f"{format_value(round(celsius, 1))} °C / {format_value(fahrenheit)} °F"


def format_pressure_pa_as_mmhg(value, unit):
    mmhg = pascals_to_mmhg(value)
    if mmhg is None:
        return f"{format_value(value)} {unit}".rstrip()
    return f"{format_value(mmhg)} mmHg"


def format_speed_ms_as_knots(value, unit):
    knots = mps_to_knots(value)
    if knots is None:
        return f"{format_value(value)} {unit}".rstrip()
    return f"{format_value(knots)} kn"


# Per-measurement display overrides: measurement_id -> (raw_value, unit) -> display string.
# Anything not listed here falls back to "<value> <unit>".
MEASUREMENT_FORMATTERS = {
    "4097": format_temperature_c,  # Air Temperature: show both C and F
    "4101": format_pressure_pa_as_mmhg,  # Barometric Pressure: Pa -> mmHg
    "4105": format_speed_ms_as_knots,  # Wind Speed: m/s -> knots
    "4191": format_speed_ms_as_knots,  # Peak Wind Gust: m/s -> knots
}


def format_reading(measurement_id, value, unit):
    formatter = MEASUREMENT_FORMATTERS.get(measurement_id)
    if formatter:
        return formatter(value, unit)
    return f"{format_value(value)} {unit}".rstrip()


# --- History chart (weather_history.py) — single numeric value + unit, not a
# combined display string, since a chart plots one y-axis. ---
MEASUREMENT_VALUE_CONVERTERS = {
    "4097": (celsius_to_fahrenheit, "°F"),
    "4101": (pascals_to_mmhg, "mmHg"),
    "4105": (mps_to_knots, "kn"),
    "4191": (mps_to_knots, "kn"),
}


def convert_value(measurement_id, value, fallback_unit):
    converter = MEASUREMENT_VALUE_CONVERTERS.get(measurement_id)
    if not converter:
        return as_float(value), fallback_unit
    convert_fn, unit = converter
    converted = convert_fn(value)
    return (converted if converted is not None else as_float(value)), unit


def fetch_current_readings(config, device_eui):
    """Fetches+parses the latest telemetry for device_eui.

    Returns (readings, error_message, http_status). On success, error_message
    is None and readings is a list of dicts:
        {measurement_id, label, unit, value (raw), display (formatted), time}
    On failure, readings is [] and error_message explains why; http_status is
    the status the caller should respond with.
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
    return max((r["time"] for r in readings if r["time"]), default=None)


# range key -> (span in milliseconds, SenseCAP `limit` cap). The cap is a
# safety valve for dense sampling (e.g. one reading every ~5 min over 30 days
# is ~8,600 points) — if a device has more history than the cap covers,
# SenseCAP returns only the most recent `limit` points within the window.
HISTORY_RANGES = {
    "24h": (24 * 3600 * 1000, 600),
    "7d": (7 * 24 * 3600 * 1000, 3000),
    "30d": (30 * 24 * 3600 * 1000, 6000),
}


def fetch_history(config, device_eui, measurement_id, range_key):
    """Fetches list_telemetry_data for one measurement over a preset range.

    Returns {"label", "unit", "points": [[epoch_ms, converted_value], ...]}
    (ascending time). Raises common.ApiError on any failure.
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
