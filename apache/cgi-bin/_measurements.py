#!/usr/bin/env python3
"""Human-readable labels/units for SenseCAP measurement IDs.

Sourced from the "List of Measurement IDs" reference
(https://sensecap-docs.seeed.cc/measurement_list.html), limited to the
sensor types relevant to a weather station. Values are (label, unit); labels are English and translated where
they're displayed (see _i18n.py).
"""

import _i18n as i18n

# Maps a SenseCAP numeric measurement_id (as a string, matching how it
# appears in API JSON) to a (label, unit) pair used for display. `unit` is
# "" for dimensionless measurements (e.g. UV Index). Only the sensor types
# relevant to a weather station are listed; anything else has no entry here
# and callers must handle that case themselves.
MEASUREMENT_LABELS = {
    "4097": ("Temperature", "°C"),
    "4098": ("Humidity", "%"),
    "4099": ("Light Intensity", "Lux"),
    "4100": ("CO2", "ppm"),
    "4101": ("Barometric Pressure", "Pa"),
    "4102": ("Soil Temperature", "°C"),
    "4103": ("Soil Moisture", "%"),
    "4104": ("Wind Direction", "°"),
    "4105": ("Wind Speed", "m/s"),
    "4113": ("Rainfall (hourly)", "mm/hour"),
    "4124": ("Water Temperature", "°C"),
    "4190": ("UV Index", ""),
    "4191": ("Peak Wind Gust", "m/s"),
    "4202": ("Dew Point Temperature", "°C"),
    "4203": ("Temperature", "°C"),
    # Displayed as a rolling 24-hour total (see _weather_readings.py's
    # RAIN_ACCUMULATION_MEASUREMENT_ID/rolling_rain_total_mm()), not
    # SenseCAP's own raw value for this measurement_id — which is a
    # running total since the station was last reset, not scoped to any
    # particular window. Label reflects that so a viewer isn't misled
    # into reading it as "since reset".
    "4213": ("Rain (Last 24h)", "mm"),
}

# Preferred display order for the common weather readings; anything not
# listed here sorts after these, by measurement_id.
_PRIORITY = [
    "4097", "4113", "4105", "4213", "4191", "4098",
    "4101", "4104", "4099", "4190", "4100", "4202",
]
# Maps each measurement_id in `_PRIORITY` to its rank (0 = first), used by
# `sort_key` below. Built once at import time rather than searching
# `_PRIORITY` on every sort comparison.
MEASUREMENT_ORDER = {measurement_id: rank for rank, measurement_id in enumerate(_PRIORITY)}


def sort_key(measurement_id):
    """Sort key placing readings in the app's preferred display order.

    Args:
        measurement_id: SenseCAP measurement_id string to rank.

    Returns:
        A tuple `(rank, measurement_id)` suitable for `sorted(..., key=...)`.
        `rank` is the measurement's position in `_PRIORITY` (0 = shown
        first); anything not in `_PRIORITY` gets `rank == len(_PRIORITY)`,
        i.e. sorted after every prioritized measurement, with ties among
        non-prioritized measurements broken alphabetically by
        `measurement_id`.
    """
    return (MEASUREMENT_ORDER.get(measurement_id, len(_PRIORITY)), measurement_id)


# Icon (see _weather_icons.py) shown for each measurement on the graphical
# dashboard. Anything not listed here falls back to a generic dot icon.
ICON_KEYS = {
    "4097": "thermometer",
    "4102": "thermometer",
    "4124": "thermometer",
    "4136": "thermometer",
    "4142": "thermometer",
    "4143": "thermometer",
    "4144": "thermometer",
    "4145": "thermometer",
    "4202": "thermometer",
    "4203": "thermometer",
    "4098": "droplet",
    "4103": "droplet",
    "4101": "gauge",
    "4104": "compass",
    "4105": "wind",
    "4191": "wind",
    "4113": "rain",
    "4213": "rain",
    "4099": "sun",
    "4190": "sun",
}

# The 16 standard compass-rose point labels, in clockwise order starting at
# North (index 0). Index `i` covers the 22.5-degree arc centered on
# `i * 22.5` degrees; see degrees_to_compass() below.
_COMPASS_POINTS = [
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
]


def degrees_to_compass(degrees):
    """Converts a wind-direction bearing (0-360) to a 16-point compass label.

    Args:
        degrees: wind-direction bearing in degrees. Any value coercible to
            float is accepted; it is normalized modulo 360 (so negative
            values or values >= 360 wrap around correctly), and values that
            can't be coerced (None, non-numeric strings) are handled
            gracefully.

    Returns:
        One of the 16 labels in `_COMPASS_POINTS` (e.g. "N", "ESE"), or
        None if `degrees` couldn't be parsed as a number.
    """
    try:
        deg = float(degrees) % 360
    except (TypeError, ValueError):
        return None
    index = round(deg / 22.5) % 16
    return _COMPASS_POINTS[index]


def uv_risk_tier(value):
    """Classify a UV Index reading into the standard risk scale.

    Args:
        value: UV Index reading. Any value coercible to float is accepted;
            values that can't be coerced (None, non-numeric strings) are
            handled gracefully. Valid readings are non-negative, typically
            in the 0-11+ range (0-2 Low, 3-5 Moderate, 6-7 High, 8-10 Very
            High, 11+ Extreme, per the standard scale implemented below).

    Returns:
        A `(status role, label)` tuple per the standard UV Index risk
        scale — status role is one of "good", "warning", "serious",
        "critical" (used to color the reading in the UI); label is one of
        "Low", "Moderate", "High", "Very High", "Extreme". Returns None if
        `value` couldn't be parsed as a number.
    """
    try:
        uv = float(value)
    except (TypeError, ValueError):
        return None
    if uv < 3:
        return ("good", i18n.t("Low"))
    if uv < 6:
        return ("warning", i18n.t("Moderate"))
    if uv < 8:
        return ("serious", i18n.t("High"))
    if uv < 11:
        return ("critical", i18n.t("Very High"))
    return ("critical", i18n.t("Extreme"))
