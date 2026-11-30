#!/usr/bin/env python3
"""SenseCAP-to-AWEKAS value mapping for the AWEKAS Publisher.

AWEKAS takes one reading as a single semicolon-separated ``val`` string
(see ``awekas_client.py`` for its full layout, which follows weewx's
long-standing AWEKAS uploader). This module produces the measurement part
of it, in the metric units AWEKAS wants, satisfying awekas/REQUIREMENTS.md
point 4:

| SenseCAP measurement        | AWEKAS value | Unit / format   |
|-----------------------------|--------------|-----------------|
| Air Temperature (4097)      | temp         | °C, 0.1         |
| Air Humidity (4098)         | humidity     | %, whole        |
| Barometric Pressure (4101)  | pressure     | hPa (Pa/100)    |
| Wind Speed (4105)           | wind         | km/h (m/s × 3.6)|
| Wind Direction (4104)       | winddir      | °, whole        |
| Peak Wind Gust (4191)       | gust         | km/h            |
| UV Index (4190)             | uv           | index, 0.01     |
| Light Intensity (4099)      | brightness   | lux, whole      |
| Soil Temperature (4102)     | soiltemp     | °C, 0.1         |
| Rainfall, hourly (4113)     | rainrate     | mm/h            |
| Rain Accumulation (4213)    | dailyrain    | mm since local midnight, via ``DailyRainTracker`` |

Unlike the other publishers, Light Intensity has a place here: AWEKAS has
a brightness-in-lux field, so no lux-to-W/m² conversion is needed. Values
are returned as already-formatted strings, so the ``val`` string can't
pick up float noise; a missing value is left out (the client sends an
empty field in its place).
"""
import math


def as_float(value):
    """Coerces `value` to a finite float, tolerating SenseCAP's mixed JSON types.

    Args:
        value: A SenseCAP ``measurement_value`` (number or numeric string).

    Returns:
        float | None: The parsed value, or ``None`` if missing, not
        numeric, or NaN/inf.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def formatted(fmt, scale=1.0, minimum=None, modulo=None):
    """Builds a converter that parses, scales, clamps, wraps and formats a value.

    Args:
        fmt (str): ``%``-style format, e.g. ``"%.1f"``.
        scale (float): Multiplier applied first (e.g. 3.6 for m/s -> km/h).
        minimum (float | None): Lower clamp, or ``None``.
        modulo (float | None): Wrap value (360 for a bearing), or ``None``.

    Returns:
        callable: ``f(value) -> str | None``.
    """
    def convert(value):
        number = as_float(value)
        if number is None:
            return None
        number *= scale
        if minimum is not None:
            number = max(minimum, number)
        if modulo is not None:
            number %= modulo
        text = fmt % number
        return "0" if text in ("-0", "-0.0", "-0.00") else text
    return convert


#: SenseCAP ``measurement_id`` -> (AWEKAS value name, converter). The
#: names are the keys ``awekas_client.build_val`` places in the string.
MEASUREMENT_TO_AWEKAS_VALUE = {
    "4097": ("temp", formatted("%.1f")),
    "4098": ("humidity", formatted("%.0f")),
    "4101": ("pressure", formatted("%.3f", scale=0.01)),
    "4104": ("winddir", formatted("%.0f", modulo=360)),
    "4105": ("wind", formatted("%.1f", scale=3.6)),
    "4113": ("rainrate", formatted("%.2f", minimum=0.0)),
    "4190": ("uv", formatted("%.2f")),
    "4191": ("gust", formatted("%.1f", scale=3.6)),
    "4099": ("brightness", formatted("%.0f", minimum=0.0)),
    "4102": ("soiltemp", formatted("%.1f")),
}

#: Rain Accumulation since reset, mm — fed to the daily rain tracker.
_RAIN_ACCUMULATION_ID = "4213"


def convert_readings_to_awekas_values(data, timestamp_ms=None, daily_rain_tracker=None):
    """Converts a poller data-file's ``data`` array into AWEKAS values.

    Args:
        data (list): The verbatim ``data`` array from ``/var/tmp/SenseCAP.data``.
        timestamp_ms (int | None): The reading's time, for the daily rain total.
        daily_rain_tracker (daily_rain_tracker.DailyRainTracker | None):
            Turns 4213 into rain since local midnight; with it or
            `timestamp_ms` missing, ``dailyrain`` is left out.

    Returns:
        dict[str, str]: Value name -> formatted value, for each mapped
        measurement that parsed, plus ``dailyrain``.
    """
    values = {}
    rain_raw = None
    for channel in data or []:
        for point in channel.get("points") or []:
            measurement_id = str(point.get("measurement_id"))
            raw = point.get("measurement_value")
            if measurement_id == _RAIN_ACCUMULATION_ID:
                rain_raw = raw
            mapping = MEASUREMENT_TO_AWEKAS_VALUE.get(measurement_id)
            if mapping is None:
                continue
            converted = mapping[1](raw)
            if converted is not None:
                values[mapping[0]] = converted

    rain_mm = as_float(rain_raw)
    if daily_rain_tracker is not None and timestamp_ms is not None and rain_mm is not None:
        values["dailyrain"] = "%.2f" % max(0.0, daily_rain_tracker.update(rain_mm, timestamp_ms))
    return values
