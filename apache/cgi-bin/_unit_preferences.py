#!/usr/bin/env python3
"""Reads the visitor's chosen display units (Temperature/Pressure/Wind
Speed) from browser cookies set by current_weather.py's client-side unit
picker (see its "Unit picker" section) — a per-browser preference, since
this CGI app has no accounts/sessions of its own to store a per-user
setting server-side. Mirrors ios/macos/the watch app's UnitPreferences.swift:
same three categories, same option sets, same defaults (Fahrenheit/inHg/
knots), so a fresh visitor sees the same units a fresh app install would.
"""
import os
from http.cookies import SimpleCookie

# Valid cookie values per category, and the fallback used when a cookie is
# absent or names something outside this set (a stale cookie from an older
# version of this app, hand-edited, etc.) — never trust the raw cookie
# value past this validation.
TEMPERATURE_UNITS = ("celsius", "fahrenheit")
PRESSURE_UNITS = ("inHg", "mmHg", "hPa")
SPEED_UNITS = ("metersPerSecond", "knots", "mph", "kph", "smootsPerFortnight")

DEFAULT_TEMPERATURE_UNIT = "fahrenheit"
DEFAULT_PRESSURE_UNIT = "inHg"
DEFAULT_SPEED_UNIT = "knots"

# category -> cookie name, shared with current_weather.py's unit-picker JS
# (which sets these same names) so the two sides never drift apart.
COOKIE_NAMES = {
    "temperature": "unit_temperature",
    "pressure": "unit_pressure",
    "speed": "unit_speed",
}


def _cookie_value(name):
    """Reads one cookie's raw value from the CGI environment.

    Args:
        name: the cookie's name.

    Returns:
        The cookie's value, or None if it's absent or the whole
        `HTTP_COOKIE` header fails to parse.
    """
    raw = os.environ.get("HTTP_COOKIE", "")
    if not raw:
        return None
    jar = SimpleCookie()
    try:
        jar.load(raw)
    except Exception:
        return None
    morsel = jar.get(name)
    return morsel.value if morsel else None


def current_units():
    """Reads the visitor's currently-selected display units from cookies.

    Returns:
        A dict {"temperature", "pressure", "speed"} of validated unit
        choice strings (see TEMPERATURE_UNITS/PRESSURE_UNITS/SPEED_UNITS) —
        a missing or unrecognized cookie for a category falls back to that
        category's default rather than propagating an invalid value.
    """
    temperature = _cookie_value(COOKIE_NAMES["temperature"])
    pressure = _cookie_value(COOKIE_NAMES["pressure"])
    speed = _cookie_value(COOKIE_NAMES["speed"])
    return {
        "temperature": temperature if temperature in TEMPERATURE_UNITS else DEFAULT_TEMPERATURE_UNIT,
        "pressure": pressure if pressure in PRESSURE_UNITS else DEFAULT_PRESSURE_UNIT,
        "speed": speed if speed in SPEED_UNITS else DEFAULT_SPEED_UNIT,
    }
