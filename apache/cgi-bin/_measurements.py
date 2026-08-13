#!/usr/bin/env python3
"""Human-readable labels/units for SenseCAP measurement IDs.

Sourced from the "List of Measurement IDs" reference
(https://sensecap-docs.seeed.cc/measurement_list.html), limited to the
sensor types relevant to a weather station. Values are (label, unit).
"""

MEASUREMENT_LABELS = {
    "4097": ("Air Temperature", "°C"),
    "4098": ("Air Humidity", "% RH"),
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
