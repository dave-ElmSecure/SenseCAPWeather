#!/usr/bin/env python3
"""Shared "latest reading" fetch + formatting logic for the human-readable
weather pages (current_weather_txt.py, current_weather.py).

Handles calling SenseCAP's view_latest_telemetry_data, turning its JSON into
a flat list of readings, and unit conversions/display formatting that are
specific to a human reader (as opposed to the raw-JSON passthrough
endpoints, which forward SenseCAP's original units untouched).
"""
import datetime
import json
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


def format_value(value):
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_temperature_c(value, unit):
    celsius = as_float(value)
    if celsius is None:
        return f"{format_value(value)} {unit}".rstrip()
    fahrenheit = celsius * 9 / 5 + 32
    return f"{format_value(round(celsius, 1))} °C / {format_value(round(fahrenheit, 1))} °F"


def format_pressure_pa_as_mmhg(value, unit):
    pascals = as_float(value)
    if pascals is None:
        return f"{format_value(value)} {unit}".rstrip()
    mmhg = pascals / 133.322
    return f"{format_value(round(mmhg, 1))} mmHg"


def format_speed_ms_as_knots(value, unit):
    meters_per_second = as_float(value)
    if meters_per_second is None:
        return f"{format_value(value)} {unit}".rstrip()
    knots = meters_per_second * 1.943844
    return f"{format_value(round(knots, 1))} kn"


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


def fetch_current_readings(config, device_eui):
    """Fetches+parses the latest telemetry for device_eui.

    Returns (readings, error_message, http_status). On success, error_message
    is None and readings is a list of dicts:
        {measurement_id, label, unit, value (raw), display (formatted), time}
    On failure, readings is [] and error_message explains why; http_status is
    the status the caller should respond with.
    """
    status, body = common.fetch_sensecap("view_latest_telemetry_data", {"device_eui": device_eui}, config)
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
