#!/usr/bin/env python3
"""Human-readable labels/units for SenseCAP measurement IDs.

Sourced from the "List of Measurement IDs" reference
(https://sensecap-docs.seeed.cc/measurement_list.html), limited to the
sensor types relevant to a weather station. Values are (label, unit).
"""

MEASUREMENT_LABELS = {
    "4097": ("Air Temperature", "°C"),
    "4098": ("Air Humidity", "%"),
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
    "4213": ("Rain Accumulation", "mm"),
}

# Preferred display order for the common weather readings; anything not
# listed here sorts after these, by measurement_id.
_PRIORITY = [
    "4097", "4098", "4101", "4105", "4104", "4191",
    "4113", "4213", "4099", "4190", "4100", "4202",
]
MEASUREMENT_ORDER = {measurement_id: rank for rank, measurement_id in enumerate(_PRIORITY)}


def sort_key(measurement_id):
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

_COMPASS_POINTS = [
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
]


def degrees_to_compass(degrees):
    """Converts a wind-direction bearing (0-360) to a 16-point compass label."""
    try:
        deg = float(degrees) % 360
    except (TypeError, ValueError):
        return None
    index = round(deg / 22.5) % 16
    return _COMPASS_POINTS[index]


# (status role, label) per the standard UV Index risk scale.
def uv_risk_tier(value):
    try:
        uv = float(value)
    except (TypeError, ValueError):
        return None
    if uv < 3:
        return ("good", "Low")
    if uv < 6:
        return ("warning", "Moderate")
    if uv < 8:
        return ("serious", "High")
    if uv < 11:
        return ("critical", "Very High")
    return ("critical", "Extreme")
