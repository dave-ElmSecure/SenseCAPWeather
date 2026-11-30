#!/usr/bin/env python3
"""Derived weather values: heat index, wind chill, degree days and ET₀.

Feeds current_weather.py's "Derived" card. Every value is computed from
SenseCAP readings the page already has — no extra data source — and is in
metric units (°C, mm); the page converts temperatures to the visitor's
chosen unit.

Unlike `_weather_readings.feels_like_c` (one "feels like" figure, shown only
when it differs from the air temperature), heat index and wind chill are
shown separately here, each whenever the NWS defines it for the current
conditions.

The native apps (Models/DerivedValues.swift, Models/DerivedValues.cs) and the
Indicator (indicator/main/format/derived.c) port this module line for line.
"""
import math

from _weather_readings import _heat_index_f

# Air temperature at or above which the NWS heat index is defined, °F.
HEAT_INDEX_MIN_F = 80.0

# Air temperature at or below which the NWS wind chill is defined, °F.
WIND_CHILL_MAX_F = 50.0

# Wind speed at or above which the NWS wind chill is defined, mph.
WIND_CHILL_MIN_MPH = 3.0

# Base temperature for heating and cooling degree days: 65 °F (18.333 °C),
# the US convention (NOAA/NWS climate reports).
DEGREE_DAY_BASE_C = (65.0 - 32.0) * 5.0 / 9.0

# Solar constant, MJ m⁻² min⁻¹ (FAO-56 eq. 21).
SOLAR_CONSTANT = 0.0820

# Converts radiation in MJ m⁻² day⁻¹ to its evaporation equivalent in mm/day
# (1 / latent heat of vaporization, FAO-56 eq. 20).
MJ_TO_MM = 0.408


def _c_to_f(c):
    """°C to °F."""
    return c * 9.0 / 5.0 + 32.0


def _f_to_c(f):
    """°F to °C."""
    return (f - 32.0) * 5.0 / 9.0


def heat_index_c(air_c, humidity):
    """The NWS heat index, when it's defined.

    Args:
        air_c: air temperature, °C, or None.
        humidity: relative humidity, 0–100 %, or None.

    Returns:
        The heat index in °C (rounded to 0.1), or None when either input is
        missing or the air is below HEAT_INDEX_MIN_F.
    """
    if air_c is None or humidity is None:
        return None
    temp_f = _c_to_f(air_c)
    if temp_f < HEAT_INDEX_MIN_F:
        return None
    return round(_f_to_c(_heat_index_f(temp_f, humidity)), 1)


def wind_chill_c(air_c, wind_mps):
    """The NWS (2001) wind chill, when it's defined.

    Args:
        air_c: air temperature, °C, or None.
        wind_mps: wind speed, m/s, or None.

    Returns:
        The wind chill in °C (rounded to 0.1), or None when either input is
        missing, the air is above WIND_CHILL_MAX_F, or the wind is below
        WIND_CHILL_MIN_MPH.
    """
    if air_c is None or wind_mps is None:
        return None
    temp_f = _c_to_f(air_c)
    wind_mph = wind_mps * 2.236936
    if temp_f > WIND_CHILL_MAX_F or wind_mph < WIND_CHILL_MIN_MPH:
        return None
    v = wind_mph ** 0.16
    return round(_f_to_c(35.74 + 0.6215 * temp_f - 35.75 * v + 0.4275 * temp_f * v), 1)


def degree_days(t_min_c, t_max_c):
    """Heating and cooling degree days for one day, by the mean-temperature method.

    Args:
        t_min_c: the day's lowest temperature, °C.
        t_max_c: the day's highest temperature, °C.

    Returns:
        (heating, cooling) in °C·days, each ≥ 0 and at most one of them
        non-zero: how far the day's mean, (min + max) / 2, sits below or
        above DEGREE_DAY_BASE_C. Multiply by 1.8 for °F·days.
    """
    mean = (t_min_c + t_max_c) / 2.0
    return max(0.0, DEGREE_DAY_BASE_C - mean), max(0.0, mean - DEGREE_DAY_BASE_C)


def extraterrestrial_radiation(lat_deg, day_of_year):
    """Daily extraterrestrial radiation Ra (FAO-56 eqs. 21–25).

    Args:
        lat_deg: latitude, degrees north (−90 to 90).
        day_of_year: 1–366.

    Returns:
        Ra in MJ m⁻² day⁻¹, ≥ 0 (0 through polar night).
    """
    phi = math.radians(lat_deg)
    dr = 1 + 0.033 * math.cos(2 * math.pi * day_of_year / 365)
    delta = 0.409 * math.sin(2 * math.pi * day_of_year / 365 - 1.39)
    ws = math.acos(max(-1.0, min(1.0, -math.tan(phi) * math.tan(delta))))
    ra = (24 * 60 / math.pi) * SOLAR_CONSTANT * dr * (
        ws * math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.sin(ws)
    )
    return max(0.0, ra)


def hargreaves_et0(t_min_c, t_max_c, lat_deg, day_of_year):
    """Reference evapotranspiration by the Hargreaves–Samani equation (FAO-56 eq. 52).

    Needs only the day's temperature range and the station's latitude —
    which is why it's used here rather than Penman–Monteith, which also
    needs solar radiation and a 2 m wind speed.

    Args:
        t_min_c: the period's lowest temperature, °C.
        t_max_c: the period's highest temperature, °C.
        lat_deg: latitude, degrees north.
        day_of_year: 1–366.

    Returns:
        ET₀ in mm/day, ≥ 0 (rounded to 0.1).
    """
    ra_mm = MJ_TO_MM * extraterrestrial_radiation(lat_deg, day_of_year)
    spread = max(0.0, t_max_c - t_min_c)
    mean = (t_min_c + t_max_c) / 2.0
    return round(max(0.0, 0.0023 * (mean + 17.8) * math.sqrt(spread) * ra_mm), 1)
