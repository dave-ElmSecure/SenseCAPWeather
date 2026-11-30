#!/usr/bin/env python3
"""SenseCAP-to-Weathercloud field mapping for the Weathercloud Publisher.

Weathercloud's device upload (``GET /v01/set`` — see
``weathercloud_client.py``) takes metric values multiplied by 10 and sent
as whole numbers: 21.4 °C is ``temp=214``, 1013.2 hPa is ``bar=10132``.
This module converts SenseCAP's own units into those fields, satisfying
weathercloud/REQUIREMENTS.md point 4:

| SenseCAP measurement        | Weathercloud field(s) | Sent as                 |
|-----------------------------|-----------------------|-------------------------|
| Air Temperature (4097)      | temp                  | °C × 10                 |
| Air Humidity (4098)         | hum                   | % (whole number)        |
| Barometric Pressure (4101)  | bar                   | hPa × 10 (= Pa / 10)    |
| Wind Direction (4104)       | wdir, wdiravg         | ° (0-359)               |
| Wind Speed (4105)           | wspd, wspdavg         | m/s × 10                |
| Peak Wind Gust (4191)       | wspdhi                | m/s × 10                |
| Rainfall, hourly (4113)     | rainrate              | mm/h × 10               |
| UV Index (4190)             | uvi                   | index × 10              |

plus fields computed from more than one measurement:

* ``dew`` — dew point (°C × 10), Magnus-Tetens, from 4097 + 4098 (same
  formula as the other publishers).
* ``chill`` — the US National Weather Service wind chill (°C × 10) from
  4097 + 4105; equal to the air temperature when it's above 10 °C (50 °F)
  or the wind is under 3 mph, where the formula doesn't apply.
* ``heat`` — the NWS heat index (°C × 10) from 4097 + 4098; equal to the
  air temperature below 26.7 °C (80 °F).
* ``rain`` — rain since local midnight (mm × 10), from Rain Accumulation
  (4213) via a caller-supplied ``daily_rain_tracker.DailyRainTracker``,
  since SenseCAP's 4213 is a total since the station was last reset.

The station's barometer reports station (absolute) pressure; Weathercloud
asks for sea-level pressure, which needs the station's altitude to
compute. It's sent as reported, the same choice the Weather Underground
publisher makes for ``baromin``.

Not mapped: Light Intensity (4099, lux — no fixed conversion to W/m²).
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


def tenths(value):
    """Converts a value already in Weathercloud's unit to its ×10 whole-number form.

    Args:
        value: Any value :func:`as_float` can parse.

    Returns:
        int | None: ``round(value * 10)``, or ``None``.
    """
    number = as_float(value)
    return None if number is None else int(round(number * 10))


def non_negative_tenths(value):
    """:func:`tenths` for a quantity that can't be negative (rain rate).

    Args:
        value: Any value :func:`as_float` can parse.

    Returns:
        int | None: ``round(max(0, value) * 10)``, or ``None``.
    """
    number = as_float(value)
    return None if number is None else int(round(max(0.0, number) * 10))


def pascals_to_hpa_tenths(value):
    """Converts pressure in Pa to Weathercloud's hPa × 10 (numerically Pa / 10).

    Args:
        value: Pressure in pascals (``4101``).

    Returns:
        int | None: e.g. 101325 Pa -> 10133, or ``None``.
    """
    number = as_float(value)
    return None if number is None else int(round(number / 10))


def whole(value):
    """Rounds a value to a whole number (humidity).

    Args:
        value: Any value :func:`as_float` can parse.

    Returns:
        int | None: ``round(value)``, or ``None``.
    """
    number = as_float(value)
    return None if number is None else int(round(number))


def bearing(value):
    """Normalizes a wind bearing to a whole number of degrees, 0-359.

    Args:
        value: Degrees, any value :func:`as_float` can parse.

    Returns:
        int | None: The bearing modulo 360, rounded, or ``None``.
    """
    degrees = as_float(value)
    return None if degrees is None else int(round(degrees)) % 360


#: Magnus-Tetens constants (dimensionless / °C), the same as every other
#: publisher's dew-point calculation.
_MAGNUS_A = 17.27
_MAGNUS_B = 237.7


def dewpoint_celsius(temp_c, relative_humidity_pct):
    """Dew point (°C) from air temperature and relative humidity (Magnus-Tetens).

    Args:
        temp_c (float | None): Air temperature, °C.
        relative_humidity_pct (float | None): Relative humidity, 0-100 %.

    Returns:
        float | None: Dew point in °C, or ``None`` if an input is missing,
        humidity is <= 0, or a denominator is zero.
    """
    if temp_c is None or relative_humidity_pct is None or relative_humidity_pct <= 0 or _MAGNUS_B + temp_c == 0:
        return None
    gamma = math.log(relative_humidity_pct / 100.0) + (_MAGNUS_A * temp_c) / (_MAGNUS_B + temp_c)
    if _MAGNUS_A - gamma == 0:
        return None
    return (_MAGNUS_B * gamma) / (_MAGNUS_A - gamma)


def wind_chill_celsius(temp_c, wind_mps):
    """The NWS wind chill (°C), or the air temperature where it doesn't apply.

    Args:
        temp_c (float | None): Air temperature, °C.
        wind_mps (float | None): Wind speed, m/s.

    Returns:
        float | None: The wind chill when the temperature is at or below
        50 °F and the wind at least 3 mph; otherwise `temp_c`. ``None`` if
        `temp_c` is missing.
    """
    if temp_c is None:
        return None
    temp_f = temp_c * 9 / 5 + 32
    if wind_mps is None or temp_f > 50:
        return temp_c
    wind_mph = wind_mps * 2.236936
    if wind_mph < 3:
        return temp_c
    v = wind_mph ** 0.16
    chill_f = 35.74 + 0.6215 * temp_f - 35.75 * v + 0.4275 * temp_f * v
    return (chill_f - 32) * 5 / 9


def heat_index_celsius(temp_c, relative_humidity_pct):
    """The NWS heat index (°C), or the air temperature below 80 °F.

    The Rothfusz regression with NWS's low/high-humidity adjustments, as
    the dashboards' feels-like temperature uses.

    Args:
        temp_c (float | None): Air temperature, °C.
        relative_humidity_pct (float | None): Relative humidity, 0-100 %.

    Returns:
        float | None: The heat index at or above 80 °F with a humidity
        reading; otherwise `temp_c`. ``None`` if `temp_c` is missing.
    """
    if temp_c is None:
        return None
    t = temp_c * 9 / 5 + 32
    rh = relative_humidity_pct
    if rh is None or t < 80:
        return temp_c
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
    return (hi - 32) * 5 / 9


#: SenseCAP ``measurement_id`` -> list of (Weathercloud field, converter).
#: See the module docstring's table.
MEASUREMENT_TO_WEATHERCLOUD_FIELDS = {
    "4097": [("temp", tenths)],
    "4098": [("hum", whole)],
    "4101": [("bar", pascals_to_hpa_tenths)],
    "4104": [("wdir", bearing), ("wdiravg", bearing)],
    "4105": [("wspd", tenths), ("wspdavg", tenths)],
    "4113": [("rainrate", non_negative_tenths)],
    "4190": [("uvi", tenths)],
    "4191": [("wspdhi", tenths)],
}

#: measurement_ids read directly for the computed fields.
_TEMPERATURE_ID = "4097"  # Air Temperature, °C
_HUMIDITY_ID = "4098"  # Air Humidity, %
_WIND_SPEED_ID = "4105"  # Wind Speed, m/s
_RAIN_ACCUMULATION_ID = "4213"  # Rain Accumulation since reset, mm


def convert_readings_to_weathercloud_fields(data, timestamp_ms=None, daily_rain_tracker=None):
    """Converts a poller data-file's ``data`` array into Weathercloud query fields.

    Args:
        data (list): The verbatim ``data`` array from ``/var/tmp/SenseCAP.data``.
        timestamp_ms (int | None): The reading's time, for the daily rain total.
        daily_rain_tracker (daily_rain_tracker.DailyRainTracker | None):
            Turns 4213's since-reset counter into rain since local
            midnight. With either this or `timestamp_ms` missing, ``rain``
            is left out.

    Returns:
        dict[str, int]: Field name -> ×10 (or whole-number) value for every
        mapped measurement that parsed, plus ``dew``/``chill``/``heat``/
        ``rain`` when their inputs are present. Unparseable measurements
        are left out. If a measurement repeats, the last one wins.
    """
    fields = {}
    raw = {}
    for channel in data or []:
        for point in channel.get("points") or []:
            measurement_id = str(point.get("measurement_id"))
            value = point.get("measurement_value")
            raw[measurement_id] = value
            for field_name, convert in MEASUREMENT_TO_WEATHERCLOUD_FIELDS.get(measurement_id, ()):
                converted = convert(value)
                if converted is not None:
                    fields[field_name] = converted

    temp_c = as_float(raw.get(_TEMPERATURE_ID))
    humidity = as_float(raw.get(_HUMIDITY_ID))
    wind_mps = as_float(raw.get(_WIND_SPEED_ID))
    for field_name, value in (
        ("dew", dewpoint_celsius(temp_c, humidity)),
        ("chill", wind_chill_celsius(temp_c, wind_mps)),
        ("heat", heat_index_celsius(temp_c, humidity)),
    ):
        if value is not None:
            fields[field_name] = int(round(value * 10))

    rain_mm = as_float(raw.get(_RAIN_ACCUMULATION_ID))
    if daily_rain_tracker is not None and timestamp_ms is not None and rain_mm is not None:
        fields["rain"] = int(round(max(0.0, daily_rain_tracker.update(rain_mm, timestamp_ms)) * 10))
    return fields
