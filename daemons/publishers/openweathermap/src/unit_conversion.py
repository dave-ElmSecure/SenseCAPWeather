#!/usr/bin/env python3
"""SenseCAP-to-OpenWeatherMap field mapping for the OpenWeatherMap Publisher.

OpenWeatherMap's Weather Stations API 3.0 (https://openweathermap.org/stations)
takes measurements as JSON in metric units, mostly SenseCAP's own, which
satisfies openweathermap/REQUIREMENTS.md point 4:

| SenseCAP measurement        | OWM field     | Unit          |
|-----------------------------|---------------|---------------|
| Air Temperature (4097)      | temperature   | °C            |
| Air Humidity (4098)         | humidity      | %             |
| Barometric Pressure (4101)  | pressure      | hPa (Pa/100)  |
| Wind Direction (4104)       | wind_deg      | ° (0-360)     |
| Wind Speed (4105)           | wind_speed    | m/s           |
| Rainfall, hourly (4113)     | rain_1h       | mm            |
| Peak Wind Gust (4191)       | wind_gust     | m/s           |

plus ``dew_point`` (°C, Magnus-Tetens from 4097 + 4098, as every
publisher computes it) and ``heat_index`` (°C, the NWS heat index, sent
only at or above 80 °F where it means something).

Not mapped: UV Index (4190) and Light Intensity (4099) — the API has no
field for either; Rain Accumulation (4213) — a since-reset counter, and
``rain_24h`` is a trailing 24-hour total this daemon can't derive from one
reading.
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


def rounded(digits, scale=1.0, minimum=None):
    """Builds a converter that parses, scales, optionally clamps, and rounds.

    Args:
        digits (int): Decimal places to keep, >= 0.
        scale (float): Multiplier applied first (e.g. 0.01 for Pa -> hPa).
        minimum (float | None): Lower clamp, or ``None`` for none.

    Returns:
        callable: ``f(value) -> float | None``.
    """
    def convert(value):
        number = as_float(value)
        if number is None:
            return None
        number *= scale
        if minimum is not None:
            number = max(minimum, number)
        return round(number, digits)
    return convert


def bearing(value):
    """Normalizes a wind bearing to 0-360°.

    Args:
        value: Degrees, any value :func:`as_float` can parse.

    Returns:
        float | None: The bearing modulo 360, to 0.1°, or ``None``.
    """
    degrees = as_float(value)
    return None if degrees is None else round(degrees % 360, 1)


#: Magnus-Tetens constants (dimensionless / °C).
_MAGNUS_A = 17.27
_MAGNUS_B = 237.7


def dewpoint_celsius(temp_c, relative_humidity_pct):
    """Dew point (°C) from air temperature and relative humidity (Magnus-Tetens).

    Args:
        temp_c (float | None): Air temperature, °C.
        relative_humidity_pct (float | None): Relative humidity, 0-100 %.

    Returns:
        float | None: Dew point rounded to 0.1 °C, or ``None`` if an input
        is missing, humidity is <= 0, or a denominator is zero.
    """
    if temp_c is None or relative_humidity_pct is None or relative_humidity_pct <= 0 or _MAGNUS_B + temp_c == 0:
        return None
    gamma = math.log(relative_humidity_pct / 100.0) + (_MAGNUS_A * temp_c) / (_MAGNUS_B + temp_c)
    if _MAGNUS_A - gamma == 0:
        return None
    return round((_MAGNUS_B * gamma) / (_MAGNUS_A - gamma), 1)


def heat_index_celsius(temp_c, relative_humidity_pct):
    """The NWS heat index (°C), only where it applies.

    Args:
        temp_c (float | None): Air temperature, °C.
        relative_humidity_pct (float | None): Relative humidity, 0-100 %.

    Returns:
        float | None: The heat index rounded to 0.1 °C at or above 80 °F,
        else ``None`` (below 80 °F the index is just the temperature).
    """
    if temp_c is None or relative_humidity_pct is None:
        return None
    t = temp_c * 9 / 5 + 32
    rh = relative_humidity_pct
    if t < 80:
        return None
    simple = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094)
    if (simple + t) / 2 < 80:
        hi = simple
    else:
        hi = (-42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
              - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
              + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh)
        if rh < 13 and 80 <= t <= 112:
            hi -= ((13 - rh) / 4) * math.sqrt((17 - abs(t - 95)) / 17)
        elif rh > 85 and 80 <= t <= 87:
            hi += ((rh - 85) / 10) * ((87 - t) / 5)
    return round((hi - 32) * 5 / 9, 1)


#: SenseCAP ``measurement_id`` -> (OWM field, converter). See the module docstring.
MEASUREMENT_TO_OWM_FIELD = {
    "4097": ("temperature", rounded(1)),
    "4098": ("humidity", rounded(0)),
    "4101": ("pressure", rounded(1, scale=0.01)),
    "4104": ("wind_deg", bearing),
    "4105": ("wind_speed", rounded(1)),
    "4113": ("rain_1h", rounded(1, minimum=0.0)),
    "4191": ("wind_gust", rounded(1)),
}

#: measurement_ids read directly for the computed fields.
_TEMPERATURE_ID = "4097"  # Air Temperature, °C
_HUMIDITY_ID = "4098"  # Air Humidity, %


def convert_readings_to_owm_fields(data):
    """Converts a poller data-file's ``data`` array into OWM measurement fields.

    Args:
        data (list): The verbatim ``data`` array from ``/var/tmp/SenseCAP.data``.

    Returns:
        dict[str, float]: Field name -> value for every mapped measurement
        that parsed, plus ``dew_point``/``heat_index`` where they apply.
        ``station_id`` and ``dt`` are added by ``owm_client``.
    """
    fields = {}
    raw = {}
    for channel in data or []:
        for point in channel.get("points") or []:
            measurement_id = str(point.get("measurement_id"))
            raw[measurement_id] = point.get("measurement_value")
            mapping = MEASUREMENT_TO_OWM_FIELD.get(measurement_id)
            if mapping is None:
                continue
            converted = mapping[1](raw[measurement_id])
            if converted is not None:
                fields[mapping[0]] = converted

    temp_c = as_float(raw.get(_TEMPERATURE_ID))
    humidity = as_float(raw.get(_HUMIDITY_ID))
    for field_name, value in (("dew_point", dewpoint_celsius(temp_c, humidity)),
                              ("heat_index", heat_index_celsius(temp_c, humidity))):
        if value is not None:
            fields[field_name] = value
    return fields
