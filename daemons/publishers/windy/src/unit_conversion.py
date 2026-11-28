#!/usr/bin/env python3
"""SenseCAP-to-Windy field mapping for the Windy Publisher.

Windy's observation-upload endpoint (Stations API v2,
https://stations.windy.com/api-reference) accepts Weather Underground's
Imperial fields too, but its native fields are metric — and mostly in
SenseCAP's own units already (°C, %, Pa, m/s, mm). This module uses those
native fields, so most values pass straight through with no conversion
and no rounding loss, satisfying windy/REQUIREMENTS.md point 4:

| SenseCAP measurement        | Windy field | Unit            |
|-----------------------------|-------------|-----------------|
| Air Temperature (4097)      | temp        | °C              |
| Air Humidity (4098)         | humidity    | %               |
| Barometric Pressure (4101)  | pressure    | Pa              |
| Wind Direction (4104)       | winddir     | ° (0-360)       |
| Wind Speed (4105)           | wind        | m/s             |
| Rainfall, hourly (4113)     | precip      | mm, last hour   |
| UV Index (4190)             | uv          | (index)         |
| Peak Wind Gust (4191)       | gust        | m/s             |

plus ``dewpoint`` (°C), computed from Air Temperature and Air Humidity
with the same Magnus-Tetens formula the Weather Underground publisher's
``unit_conversion.py`` uses — reimplemented rather than imported, same
reasoning that module gives (independent daemons that happen to need the
same arithmetic).

Not mapped, and simply left out of the upload rather than guessed:
    * Light Intensity (``4099``, Lux) — no fixed conversion to Windy's
      ``solarradiation`` (W/m²), same reasoning as the WU publisher.
    * Rain Accumulation (``4213``) — a running total since the station was
      last reset; Windy has no field for it (``precip`` is the last hour,
      which ``4113`` already is), so unlike the WU/PWSWeather publishers
      this daemon needs no daily-rain tracker.
"""
import math


def as_float(value):
    """Coerces `value` to a float, tolerating SenseCAP's mixed JSON types.

    Args:
        value: A SenseCAP ``measurement_value`` — normally a number, but
            some channels report these as strings, so either is accepted.

    Returns:
        float | None: The parsed value, or ``None`` if `value` is missing,
        not numeric, or not finite (NaN/inf) — treated as "no reading for
        this measurement right now" by every caller, not as an error.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def rounded(digits):
    """Builds a converter that parses a value and rounds it.

    Args:
        digits (int): Decimal places to keep, 0 or more.

    Returns:
        callable: ``f(value) -> float | None`` — :func:`as_float` of the
        value, rounded to `digits` places, or ``None`` if unparseable.
    """
    def convert(value):
        number = as_float(value)
        return None if number is None else round(number, digits)
    return convert


def bearing(value):
    """Normalizes a SenseCAP wind-direction bearing to Windy's 0-360°.

    Args:
        value: Degrees, any value :func:`as_float` can parse.

    Returns:
        float | None: The bearing modulo 360, rounded to 0.1°, or ``None``.
    """
    degrees = as_float(value)
    return None if degrees is None else round(degrees % 360, 1)


def non_negative(digits):
    """Builds a converter for a quantity that can't be negative (rain).

    Args:
        digits (int): Decimal places to keep, 0 or more.

    Returns:
        callable: ``f(value) -> float | None`` — the parsed value clamped to
        at least 0 and rounded to `digits` places, or ``None``.
    """
    def convert(value):
        number = as_float(value)
        return None if number is None else round(max(0.0, number), digits)
    return convert


#: Magnus-Tetens approximation constants (dimensionless / °C), valid to
#: about ±0.4 °C over the range weather stations see — same constants as
#: the Weather Underground publisher's unit_conversion.py.
_MAGNUS_A = 17.27
_MAGNUS_B = 237.7


def dewpoint_celsius(temp_c, relative_humidity_pct):
    """Computes dew point (°C) from air temperature and relative humidity.

    Magnus-Tetens: ``gamma = ln(RH/100) + a*T/(b+T)``, ``Td = b*gamma/(a-gamma)``.

    Args:
        temp_c: Air temperature, °C (``4097``).
        relative_humidity_pct: Relative humidity, 0-100 % (``4098``).

    Returns:
        float | None: Dew point in °C rounded to 0.1, or ``None`` if either
        input is missing, humidity is <= 0, or the formula's denominator is
        zero.
    """
    temp = as_float(temp_c)
    humidity = as_float(relative_humidity_pct)
    if temp is None or humidity is None or humidity <= 0 or _MAGNUS_B + temp == 0:
        return None
    gamma = math.log(humidity / 100.0) + (_MAGNUS_A * temp) / (_MAGNUS_B + temp)
    denominator = _MAGNUS_A - gamma
    if denominator == 0:
        return None
    return round((_MAGNUS_B * gamma) / denominator, 1)


#: SenseCAP ``measurement_id`` -> (Windy field name, converter). See the
#: module docstring's table. ``dewpoint`` is absent: it's computed from two
#: measurements at once by :func:`dewpoint_celsius`.
MEASUREMENT_TO_WINDY_FIELD = {
    "4097": ("temp", rounded(1)),  # Air Temperature, °C
    "4098": ("humidity", rounded(0)),  # Air Humidity, %
    "4101": ("pressure", rounded(0)),  # Barometric Pressure, Pa
    "4104": ("winddir", bearing),  # Wind Direction, °
    "4105": ("wind", rounded(1)),  # Wind Speed, m/s
    "4113": ("precip", non_negative(1)),  # Rainfall (last hour), mm
    "4190": ("uv", rounded(1)),  # UV Index
    "4191": ("gust", rounded(1)),  # Peak Wind Gust, m/s
}

#: measurement_ids read directly by convert_readings_to_windy_fields() for
#: the computed dew point.
_TEMPERATURE_MEASUREMENT_ID = "4097"  # Air Temperature, °C
_HUMIDITY_MEASUREMENT_ID = "4098"  # Air Humidity, %


def convert_readings_to_windy_fields(data):
    """Converts a poller data-file's ``data`` array into Windy query fields.

    Args:
        data (list): The verbatim ``data`` array from
            ``/var/tmp/SenseCAP.data`` (SenseCAP's
            ``view_latest_telemetry_data`` shape: channels, each with a
            ``points`` list of ``{"measurement_id", "measurement_value"}``).

    Returns:
        dict[str, float]: Windy field name -> value, one entry per mapped
        measurement that parsed as a number, plus ``dewpoint`` when both
        temperature and humidity are present. Unmapped or unparseable
        measurements are left out (degrade by omission, like the other
        publishers). If a channel repeats a measurement, the last wins.
    """
    fields = {}
    temp_c = None
    humidity_pct = None
    for channel in data or []:
        for point in channel.get("points") or []:
            measurement_id = str(point.get("measurement_id"))
            raw_value = point.get("measurement_value")
            if measurement_id == _TEMPERATURE_MEASUREMENT_ID:
                temp_c = raw_value
            elif measurement_id == _HUMIDITY_MEASUREMENT_ID:
                humidity_pct = raw_value
            mapping = MEASUREMENT_TO_WINDY_FIELD.get(measurement_id)
            if mapping is None:
                continue
            field_name, convert_fn = mapping
            converted = convert_fn(raw_value)
            if converted is not None:
                fields[field_name] = converted

    dewpoint = dewpoint_celsius(temp_c, humidity_pct)
    if dewpoint is not None:
        fields["dewpoint"] = dewpoint
    return fields
