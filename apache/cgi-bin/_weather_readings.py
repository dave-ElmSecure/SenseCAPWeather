#!/usr/bin/env python3
"""Shared "latest reading" and "history" fetch + formatting logic for the
human-readable weather pages (current_weather_txt.py, current_weather.py)
and the history-chart endpoint (weather_history.py).

Handles calling SenseCAP, turning its JSON into flat reading lists, and
unit conversions/display formatting that are specific to a human reader (as
opposed to the raw-JSON passthrough endpoints, which forward SenseCAP's
original units untouched).
"""
import datetime
import json
import math
import time
from zoneinfo import ZoneInfo

import _cache as cache
import _common as common
import _i18n as i18n
from _measurements import MEASUREMENT_LABELS, sort_key


def format_time(iso_time, tz_name):
    """Format an ISO-8601 timestamp as a human-readable local date/time string.

    Args:
        iso_time: ISO-8601 timestamp string (optionally "Z"-suffixed), or
            anything that fails to parse (None, malformed string) — handled
            gracefully.
        tz_name: IANA timezone name (e.g. "America/Los_Angeles") to convert
            into; falls back to UTC if the name is invalid/unknown.

    Returns:
        A string like "Jan 1, 2024 13:45:00 PST", or `iso_time` itself (or
        "an unknown time" if it's falsy) when parsing fails.
    """
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return iso_time or i18n.t("an unknown time")
    try:
        local_dt = dt.astimezone(ZoneInfo(tz_name))
    except Exception:  # unknown tz name; fall back to UTC rather than failing the page
        local_dt = dt.astimezone(datetime.timezone.utc)
    # %-d (no-pad day) is a glibc/BSD strftime extension the Windows CRT
    # rejects outright with "Invalid format string"; interpolating the day
    # ourselves keeps the output byte-identical on every platform. The month
    # name comes from _i18n, in the visitor's language.
    return f"{i18n.full_date(local_dt)} {local_dt.strftime('%H:%M:%S %Z')}"


def parse_iso_to_epoch_ms(iso_time):
    """Parse an ISO-8601 timestamp (optionally "Z"-suffixed) to epoch milliseconds.

    Args:
        iso_time: ISO-8601 timestamp string, or anything that fails to
            parse (None, malformed string, non-string) — handled
            gracefully.

    Returns:
        Epoch time in whole milliseconds (int), or None if `iso_time`
        couldn't be parsed.
    """
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None
    return round(dt.timestamp() * 1000)


def format_value(value):
    """Format a raw measurement value for display.

    Args:
        value: the raw value to format; typically a float, int, or string
            as returned by SenseCAP.

    Returns:
        `value` formatted with Python's general float format (`%g`,
        trimming insignificant trailing zeros) if it's a float, otherwise
        its plain `str()` form.
    """
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def as_float(value):
    """Best-effort coercion of a raw measurement value to a float.

    Args:
        value: value to coerce; may already be numeric, a numeric string,
            None, or something uncoercible.

    Returns:
        `value` as a float, or None if it can't be coerced.
    """
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --- Raw unit converters (single source of truth for the conversion math) ---


def celsius_to_fahrenheit(value):
    """Convert a Celsius temperature to Fahrenheit.

    Args:
        value: temperature in degrees Celsius; coerced via `as_float`.

    Returns:
        The Fahrenheit value rounded to 1 decimal place, or None if `value`
        isn't numeric.
    """
    celsius = as_float(value)
    return None if celsius is None else round(celsius * 9 / 5 + 32, 1)


def fahrenheit_to_celsius(value):
    """Convert a Fahrenheit temperature to Celsius — the inverse of
    `celsius_to_fahrenheit`. Used by `_forecast.py` to normalize NWS's
    forecast temperatures (reported in °F) into this module's canonical
    Celsius before running them through `TEMPERATURE_CONVERTERS`, the same
    way SenseCAP's own (already-Celsius) readings do.

    Args:
        value: temperature in degrees Fahrenheit; coerced via `as_float`.

    Returns:
        The Celsius value rounded to 1 decimal place, or None if `value`
        isn't numeric.
    """
    fahrenheit = as_float(value)
    return None if fahrenheit is None else round((fahrenheit - 32) * 5 / 9, 1)


def pascals_to_inhg(value):
    """Convert a pressure reading from pascals to inches of mercury.

    Args:
        value: pressure in pascals (Pa); coerced via `as_float`.

    Returns:
        The inHg value rounded to 2 decimal places, or None if `value`
        isn't numeric. Same conversion factor as
        daemons/publishers/weather_underground/src/unit_conversion.py's
        `pascals_to_inhg` (independent reimplementation, same reasoning as
        that module's docstring gives for not sharing code with this one).
    """
    pascals = as_float(value)
    return None if pascals is None else round(pascals * 0.0002953, 2)


def pascals_to_mmhg(value):
    """Convert a pressure reading from pascals to millimeters of mercury.

    Args:
        value: pressure in pascals (Pa); coerced via `as_float`.

    Returns:
        The mmHg value rounded to 1 decimal place, or None if `value` isn't
        numeric.
    """
    pascals = as_float(value)
    return None if pascals is None else round(pascals / 133.322, 1)


def pascals_to_hpa(value):
    """Convert a pressure reading from pascals to hectopascals.

    Args:
        value: pressure in pascals (Pa); coerced via `as_float`.

    Returns:
        The hPa value rounded to 1 decimal place, or None if `value` isn't
        numeric.
    """
    pascals = as_float(value)
    return None if pascals is None else round(pascals / 100, 1)


def mps_to_knots(value):
    """Convert a speed reading from meters/second to knots.

    Args:
        value: speed in meters per second (m/s); coerced via `as_float`.

    Returns:
        The knots value rounded to 1 decimal place, or None if `value`
        isn't numeric.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * 1.943844, 1)


def mps_to_mph(value):
    """Convert a speed reading from meters/second to miles/hour.

    Args:
        value: speed in meters per second (m/s); coerced via `as_float`.

    Returns:
        The mph value rounded to 1 decimal place, or None if `value` isn't
        numeric.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * 2.236936, 1)


def mps_to_kph(value):
    """Convert a speed reading from meters/second to kilometers/hour.

    Args:
        value: speed in meters per second (m/s); coerced via `as_float`.

    Returns:
        The km/h value rounded to 1 decimal place, or None if `value`
        isn't numeric.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * 3.6, 1)


# One smoot, in meters — the height of Oliver R. Smoot, used since 1958 to
# mark off Cambridge, Massachusetts's Harvard Bridge in 5'7" increments
# (https://en.wikipedia.org/wiki/Smoot).
_SMOOT_METERS = 1.7018
# One fortnight, in seconds (14 days).
_FORTNIGHT_SECONDS = 14 * 24 * 3600


def mps_to_smoots_per_fortnight(value):
    """Convert a speed reading from meters/second to smoots/fortnight, a
    deliberately whimsical unit choice (see `_SMOOT_METERS`) offered
    alongside the serious wind-speed units above by request.

    Args:
        value: speed in meters per second (m/s); coerced via `as_float`.

    Returns:
        The smoots/fortnight value rounded to the nearest whole smoot
        (at this unit's scale — a light breeze already runs well into the
        millions — a fractional smoot carries no meaningful precision), or
        None if `value` isn't numeric.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * _FORTNIGHT_SECONDS / _SMOOT_METERS)


def mph_to_mps(value):
    """Convert a speed reading from miles/hour to meters/second — the
    inverse of `mps_to_mph`. Used by `_forecast.py` to normalize the
    numbers parsed out of NWS's wind-speed/gust text (reported in mph)
    into this module's canonical m/s before running them through
    `SPEED_CONVERTERS`, the same way SenseCAP's own (already-m/s) readings
    do.

    Args:
        value: speed in miles per hour; coerced via `as_float`.

    Returns:
        The m/s value (unrounded — an intermediate step, not a final
        display value; whatever `SPEED_CONVERTERS` converts it to next
        does the actual display-rounding), or None if `value` isn't
        numeric.
    """
    mph = as_float(value)
    return None if mph is None else mph / 2.236936


# --- "Latest reading" display strings (current_weather / current_weather_txt) ---

# Per-category converters: unit choice -> (convert_fn, display_unit_suffix).
# `convert_fn` takes the raw SenseCAP value and returns the value in that
# unit, or None if it can't be converted. Mirrors
# ios/macos/SenseCAP_Weather/Formatting/UnitPreferences.swift's (and its
# ios/"SenseCAP_Weather Watch App" counterpart's)
# TemperatureUnit/PressureUnit/SpeedUnit enums exactly (same option sets,
# same conversion math) — `_unit_preferences.py` reads which one is
# currently selected (from a browser cookie) into a dict of category ->
# choice, passed as `units` below.
TEMPERATURE_CONVERTERS = {
    "celsius": (as_float, "°C"),  # SenseCAP's own raw unit — pass-through
    "fahrenheit": (celsius_to_fahrenheit, "°F"),
}
PRESSURE_CONVERTERS = {
    "inHg": (pascals_to_inhg, "inHg"),
    "mmHg": (pascals_to_mmhg, "mmHg"),
    "hPa": (pascals_to_hpa, "hPa"),
}
SPEED_CONVERTERS = {
    "metersPerSecond": (as_float, "m/s"),  # SenseCAP's own raw unit — pass-through
    "knots": (mps_to_knots, "kn"),
    "mph": (mps_to_mph, "mph"),
    "kph": (mps_to_kph, "km/h"),
    "smootsPerFortnight": (mps_to_smoots_per_fortnight, "s/f"),
}

# measurement_id -> (units-dict key, that category's converters above).
# Anything not listed here has no unit preference — format_reading()/
# convert_value() fall back to "<value> <unit>" (SenseCAP's raw unit)
# for it.
MEASUREMENT_UNIT_CATEGORY = {
    "4097": ("temperature", TEMPERATURE_CONVERTERS),  # Temperature
    "4101": ("pressure", PRESSURE_CONVERTERS),  # Barometric Pressure
    "4105": ("speed", SPEED_CONVERTERS),  # Wind Speed
    "4191": ("speed", SPEED_CONVERTERS),  # Peak Wind Gust
}

# SenseCAP's Rain Accumulation measurement — a running total since the
# station was last reset (weeks or months, potentially), not scoped to
# any particular window. fetch_current_readings() below replaces its raw
# value with a computed rolling 24-hour total (see
# rolling_rain_total_mm()/_rain_last_24h_mm()) before it's ever displayed,
# rather than showing SenseCAP's own since-reset figure — see
# _measurements.MEASUREMENT_LABELS's "4213" entry for why the label
# itself was also changed to say so.
RAIN_ACCUMULATION_MEASUREMENT_ID = "4213"


# Measurement ids whose tile value is always rendered with exactly one
# decimal place, rather than `format_value()`'s general `%g` (significant
# digits) treatment: Rainfall (hourly) and Rain (Last 24h). A rain figure
# is a sum of tipping-bucket increments (0.254 mm apiece), so `%g` renders
# it as a long tail of digits ("3.048", "0.762") that reads as precision
# the measurement doesn't have, and sheds decimals as the figure crosses
# each order of magnitude. Mirrored by the native apps' own tile
# formatters (e.g. ios/SenseCAP_Weather/Formatting/UnitConversion.swift's
# ReadingFormatter.displayString).
RAIN_ONE_DECIMAL_MEASUREMENT_IDS = ("4113", RAIN_ACCUMULATION_MEASUREMENT_ID)


def _category_converter(measurement_id, units):
    """Looks up the (convert_fn, display_unit) for one measurement, per `units`.

    Args:
        measurement_id: SenseCAP measurement_id string.
        units: dict of category -> chosen unit string, as returned by
            `_unit_preferences.current_units()`.

    Returns:
        `(convert_fn, display_unit)` for `measurement_id`'s category and
        chosen unit, or None if `measurement_id` has no registered
        category, or `units` names a choice that category doesn't
        recognize (defensive — `_unit_preferences.current_units()` already
        validates, but a caller could pass a raw dict of its own).
    """
    category = MEASUREMENT_UNIT_CATEGORY.get(measurement_id)
    if not category:
        return None
    category_key, converters = category
    return converters.get(units.get(category_key))


def format_reading(measurement_id, value, unit, units):
    """Format one reading's value for human display, in the caller's chosen unit.

    Args:
        measurement_id: SenseCAP measurement_id string identifying the
            reading type; looked up in `MEASUREMENT_UNIT_CATEGORY`.
        value: the raw measurement value.
        unit: SenseCAP's own unit string for this measurement, used as a
            fallback display when there's no registered category or the
            conversion fails.
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`).

    Returns:
        e.g. "69.8 °F" (or "21.0 °C", depending on `units`), or
        "<value> <unit>" via `format_value` if `measurement_id` has no
        registered category or `value` isn't numeric.
    """
    # Rain has no unit conversion to apply (no MEASUREMENT_UNIT_CATEGORY
    # entry), just a fixed decimal place — see
    # RAIN_ONE_DECIMAL_MEASUREMENT_IDS. A non-numeric value falls through
    # to the general handling below rather than being forced into a float
    # format it may not fit.
    if measurement_id in RAIN_ONE_DECIMAL_MEASUREMENT_IDS:
        numeric = as_float(value)
        if numeric is not None:
            return f"{numeric:.1f} {unit}".rstrip()

    converter = _category_converter(measurement_id, units)
    if not converter:
        return f"{format_value(value)} {unit}".rstrip()
    convert_fn, suffix = converter
    converted = convert_fn(value)
    if converted is None:
        return f"{format_value(value)} {unit}".rstrip()
    return f"{format_value(converted)} {suffix}"


# --- History chart (weather_history.py) — single numeric value + unit, not a
# combined display string, since a chart plots one y-axis. ---


def convert_value(measurement_id, value, fallback_unit, units):
    """Convert one chart data point's value to its display unit, if applicable.

    Args:
        measurement_id: SenseCAP measurement_id string identifying the
            reading type; looked up in `MEASUREMENT_UNIT_CATEGORY`.
        value: the raw measurement value to convert.
        fallback_unit: unit string to report when `measurement_id` has no
            registered category (i.e. `value` is used as-is, just coerced
            to float).
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`).

    Returns:
        A `(converted_value, unit)` tuple. `converted_value` is the
        converter's output (falling back to `as_float(value)` if the
        converter itself returns None, e.g. for an unparseable raw value),
        or plain `as_float(value)` when there's no registered category for
        this measurement.
    """
    converter = _category_converter(measurement_id, units)
    if not converter:
        return as_float(value), fallback_unit
    convert_fn, unit = converter
    converted = convert_fn(value)
    return (converted if converted is not None else as_float(value)), unit


def fetch_current_readings(config, device_eui, units):
    """Fetches+parses the latest telemetry for device_eui.

    Args:
        config: dict of settings loaded from config.ini, forwarded to
            `common.fetch_sensecap_cached`.
        device_eui: the SenseCAP device EUI to fetch readings for.
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`), used to format each
            reading's `display` string.

    Returns:
        A `(readings, error_message, http_status)` tuple. On success,
        error_message is None and readings is a list of dicts:
            {measurement_id, label, unit, value (raw), display (formatted), time}
        sorted into the app's preferred display order (see
        `_measurements.sort_key`). On failure, readings is [] and
        error_message explains why; http_status is the status the caller
        should respond with.
    """
    status, body = common.fetch_sensecap_cached("view_latest_telemetry_data", {"device_eui": device_eui}, config)
    if status != 200:
        return [], i18n.tf("SenseCAP returned HTTP {0}", status), status

    payload = json.loads(body)
    if str(payload.get("code")) != "0":
        return [], payload.get("msg") or i18n.t("SenseCAP returned an error"), 200

    readings = []
    for channel in payload.get("data", []):
        for point in channel.get("points", []):
            measurement_id = str(point.get("measurement_id"))
            label, unit = MEASUREMENT_LABELS.get(measurement_id, ("Measurement {0}", ""))
            label = i18n.tf(label, measurement_id)
            value = point.get("measurement_value")
            readings.append(
                {
                    "measurement_id": measurement_id,
                    "label": label,
                    "unit": unit,
                    "value": value,
                    "display": format_reading(measurement_id, value, unit, units),
                    "time": point.get("time"),
                }
            )
    readings.sort(key=lambda r: sort_key(r["measurement_id"]))

    # Replace SenseCAP's raw since-last-reset Rain Accumulation value (if
    # this reading has one) with a computed rolling 24-hour total — see
    # RAIN_ACCUMULATION_MEASUREMENT_ID's comment above. Degrades by
    # omitting the reading entirely (rather than showing the misleading
    # raw value, or failing the whole page) if the extra history fetch
    # this needs can't be completed this cycle — same
    # degrade-by-omission approach `current_weather.py`'s
    # `render_air_quality_tile()` uses for its own extra external fetch.
    rain_index = next(
        (i for i, r in enumerate(readings) if r["measurement_id"] == RAIN_ACCUMULATION_MEASUREMENT_ID), None
    )
    if rain_index is not None:
        try:
            total_mm = _rain_last_24h_mm(config, device_eui, units)
        except Exception:
            del readings[rain_index]
        else:
            rain_unit = readings[rain_index]["unit"]
            readings[rain_index] = {
                **readings[rain_index],
                "value": total_mm,
                "display": format_reading(RAIN_ACCUMULATION_MEASUREMENT_ID, total_mm, rain_unit, units),
            }

    return readings, None, 200


def latest_time(readings):
    """Find the most recent reading timestamp in a list of readings.

    Args:
        readings: list of reading dicts as produced by
            `fetch_current_readings` (each with a "time" key).

    Returns:
        The lexicographically (== chronologically, for ISO-8601 strings)
        greatest non-empty "time" value, or None if `readings` is empty or
        none have a time.
    """
    return max((r["time"] for r in readings if r["time"]), default=None)


# range key -> (span in milliseconds, SenseCAP `limit` cap). The cap is a
# safety valve for dense sampling (e.g. one reading every ~5 min over 30 days
# is ~8,600 points) — if a device has more history than the cap covers,
# SenseCAP returns only the most recent `limit` points within the window.
# Valid keys are exactly "24h", "7d", "30d" — anything else is rejected by
# fetch_history() below.
HISTORY_RANGES = {
    "24h": (24 * 3600 * 1000, 600),
    "7d": (7 * 24 * 3600 * 1000, 3000),
    "30d": (30 * 24 * 3600 * 1000, 6000),
}


def fetch_history(config, device_eui, measurement_id, range_key, units, lead_in_ms=0):
    """Fetches list_telemetry_data for one measurement over a preset range.

    Args:
        config: dict of settings loaded from config.ini, forwarded to
            `common.fetch_sensecap`.
        device_eui: the SenseCAP device EUI to fetch history for.
        measurement_id: SenseCAP measurement_id string identifying which
            sensor reading to chart.
        range_key: preset lookback window; must be one of the keys in
            `HISTORY_RANGES` ("24h", "7d", "30d").
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`), used to convert each
            point's value.
        lead_in_ms: extra history to fetch from *before* `range_key`'s own
            window, in milliseconds, for a caller that needs earlier
            readings to compute the values it plots. Defaults to 0 (fetch
            exactly the range). Rain Accumulation is the one caller that
            passes a non-zero value: each of its plotted points is a
            24-hour trailing total, so it needs a further 24 hours of
            readings behind the window it draws — see
            `rain_trailing_totals()`. The `limit` cap is scaled by the
            same proportion, so the lead-in can't push the range's own
            points past it.

    Returns:
        {"label", "unit", "points": [[epoch_ms, converted_value], ...]}
        (ascending time), with values converted to their display unit via
        `convert_value()`/`MEASUREMENT_UNIT_CATEGORY` where one exists.

    Raises:
        common.ApiError: status 400 if `range_key` isn't a recognized
            preset, or any error `common.fetch_sensecap` raises/reports
            (non-200 status, SenseCAP application-level error).
    """
    window = HISTORY_RANGES.get(range_key)
    if not window:
        raise common.ApiError(400, f"Invalid range '{range_key}' (expected one of: {', '.join(HISTORY_RANGES)})")
    span_ms, limit = window
    now_ms = round(time.time() * 1000)
    fetch_span_ms = span_ms + max(0, lead_in_ms)
    fetch_limit = round(limit * fetch_span_ms / span_ms)

    query = {
        "device_eui": device_eui,
        "measurement_id": measurement_id,
        "time_start": now_ms - fetch_span_ms,
        "time_end": now_ms,
        "limit": fetch_limit,
    }
    status, body = common.fetch_sensecap("list_telemetry_data", query, config)
    if status != 200:
        raise common.ApiError(status, i18n.tf("SenseCAP returned HTTP {0}", status))

    payload = json.loads(body)
    if str(payload.get("code")) != "0":
        raise common.ApiError(502, payload.get("msg") or i18n.t("SenseCAP returned an error"))

    # Shape: data.list = [ [[channel_index, measurement_id], ...], [[[value, iso_time], ...], ...] ]
    # — one values-array per metadata entry, aligned by index.
    raw_list = payload.get("data", {}).get("list") or [[], []]
    series_lists = raw_list[1] if len(raw_list) > 1 else []

    label, fallback_unit = MEASUREMENT_LABELS.get(measurement_id, ("Measurement {0}", ""))
    label = i18n.tf(label, measurement_id)
    # The display unit is fixed for the whole response (it depends only on
    # measurement_id/units, not any individual point's value) — computed
    # once via a dummy conversion rather than inside the loop below, so an
    # empty `series_lists` still reports the correct unit rather than
    # falling back to SenseCAP's raw one.
    _, unit = convert_value(measurement_id, 0, fallback_unit, units)

    points = []
    for series in series_lists:
        for value, iso_time in series:
            ts = parse_iso_to_epoch_ms(iso_time)
            converted, _ = convert_value(measurement_id, value, fallback_unit, units)
            if ts is None or converted is None:
                continue
            points.append([ts, converted])
    points.sort(key=lambda p: p[0])

    return {"label": label, "unit": unit, "points": points}


# Width of the trailing window each point of a Rain Accumulation chart
# covers, in milliseconds: 24 hours. Matches the window
# `rolling_rain_total_mm()` is used for on the tiles, so the newest point
# on any of the chart's ranges is the same figure the "Rain (Last 24h)"
# tile shows. Not configurable.
RAIN_TRAILING_WINDOW_MS = 24 * 3600 * 1000


def rain_trailing_totals(history, window_ms=RAIN_TRAILING_WINDOW_MS, display_start_ms=None):
    """Re-expresses a raw Rain Accumulation history as a trailing-window series.

    SenseCAP reports "4213" as a running total *since the station was
    last reset* (see RAIN_ACCUMULATION_MEASUREMENT_ID's comment above),
    so charting `fetch_history`'s points for it as-is — the way every
    other measurement is charted — draws a line that only ever climbs, at
    a magnitude and baseline unrelated to the "Rain (Last 24h)" figure on
    the tile the chart was opened from. This gives every point the same
    meaning that tile has — rain that fell in the 24 hours ending at that
    point — just asked at each point's own moment rather than at "now",
    so the newest point equals the tile's own figure.

    Each point's total is computed against a reset-safe running
    cumulative (the same per-reading delta rule as
    `rolling_rain_total_mm()` above, including its treatment of a
    mid-window station reset) rather than by subtracting two raw readings
    directly — a raw subtraction across a reset would report *negative*
    rainfall.

    `history` is expected to reach a full `window_ms` back *before*
    `display_start_ms`, so the leftmost plotted point already has a
    complete window behind it — that's why weather_history.py fetches
    with a `lead_in_ms`. Where that lead-in isn't available anyway (a
    station newer than the window, say), the total is computed from
    whatever history there is, which under-reports rather than failing.

    Kept a separate function from `fetch_history` (rather than folded
    into it) so `_rain_last_24h_mm` below still sees the raw since-reset
    series it computes the tile's total from; only the chart endpoint
    applies this.

    Args:
        history: a `fetch_history()` result for
            RAIN_ACCUMULATION_MEASUREMENT_ID — a dict with "label",
            "unit", and "points" as [epoch_ms, raw_value] pairs ascending
            by time. Values are in millimeters ("4213" has no entry in
            MEASUREMENT_UNIT_CATEGORY, so `fetch_history` never converts
            them), and so are this function's outputs.
        window_ms: width of the trailing window each point covers, in
            milliseconds; must be > 0. Defaults to
            RAIN_TRAILING_WINDOW_MS (24 hours).
        display_start_ms: points earlier than this epoch-milliseconds
            timestamp are used only as lead-in for later points' windows,
            and are not returned. None (the default) returns a value for
            every input point.

    Returns:
        dict: the same "label"/"unit" as `history`, with "points" replaced
        by [[epoch_ms, mm_in_the_trailing_window], ...] — one entry per
        input point at or after `display_start_ms`, in the same ascending
        order, every value >= 0.0 — plus "cumulative": a list parallel to
        "points" (same length, same order) of the reset-safe running rain
        total, in mm, at each of those points (non-decreasing, >= 0.0,
        measured from the first input point, lead-in included). Only its
        differences mean anything: the rain that fell between returned
        points i and j (i <= j) is cumulative[j] - cumulative[i]. That is
        what lets current_weather.py's chart show the rain total for
        whatever stretch is on screen as the user zooms — the overlapping
        trailing-window "points" can't be combined to give it — and it
        equals `rolling_rain_total_mm()` over the raw readings from i to j,
        the same rule the tile uses.
    """
    points = history["points"]
    # Pass 1: a monotonically non-decreasing "rain so far" figure for each
    # reading, summing only non-negative deltas — the series a window
    # total can safely be taken as a difference of.
    cumulative = []
    running_total = 0.0
    previous = None
    for _, value in points:
        if previous is not None:
            running_total += max(0.0, value - previous if value >= previous else value)
        cumulative.append(running_total)
        previous = value

    # Pass 2: each point's total is its own cumulative minus the
    # cumulative at the first reading inside its window — the same baseline
    # `rolling_rain_total_mm()` effectively uses (the earliest reading in a
    # window contributes nothing to that window's total), which is what
    # makes the newest point here equal the tile's figure exactly. Rain
    # that fell between the last reading before the window and the first
    # one inside it is therefore left out rather than counted whole.
    # `window_index` only ever moves forward, so this stays O(n) overall
    # rather than searching back from every point.
    totals = []
    # The pass-1 cumulative at each *returned* point, kept parallel to
    # `totals` — see the "cumulative" entry in this function's Returns.
    displayed_cumulative = []
    window_index = 0
    for index, (timestamp, _) in enumerate(points):
        window_start = timestamp - window_ms
        while window_index < index and points[window_index][0] < window_start:
            window_index += 1
        # window_index == 0 with history that doesn't reach a full window
        # back means a baseline of 0.0 — see this function's docstring.
        if display_start_ms is not None and timestamp < display_start_ms:
            continue
        totals.append([timestamp, max(0.0, cumulative[index] - cumulative[window_index])])
        displayed_cumulative.append(cumulative[index])

    return {
        "label": history["label"],
        "unit": history["unit"],
        "points": totals,
        "cumulative": displayed_cumulative,
    }


def rolling_rain_total_mm(values_ascending):
    """Sums the rain that fell across an ascending series of raw Rain
    Accumulation (measurement_id "4213") readings.

    SenseCAP reports "4213" as a running total *since the station was
    last reset* (see RAIN_ACCUMULATION_MEASUREMENT_ID's comment above),
    not scoped to any particular window. This turns a series of those raw
    readings — e.g. every point `fetch_history` returns for "4213" over
    the last 24 hours — into an actual rain total for that window, by
    summing only the (non-negative) increase between each consecutive
    pair. If the raw counter is ever found to be *lower* than the
    previous reading in the series, that means the station's own counter
    was reset independently (a reboot or a manual reset) sometime between
    those two readings — there's no way to know exactly how much rain
    fell in the gap right around that reset, so the whole post-reset
    reading is counted as new rain rather than lost (best-effort, same
    spirit as the daemons' identical caveat — see e.g.
    daemons/publishers/weather_underground/src/daily_rain_tracker.py's
    module docstring). Stateless and computed fresh from whatever window
    of history the caller supplies — unlike those daemons (long-running
    background processes that see one new reading at a time and so need
    to persist a running total across restarts), this is a plain
    request/response CGI script with no state to persist between
    invocations; SenseCAP's own history is the only "state" this needs,
    re-fetched each time via `fetch_history`.

    Args:
        values_ascending: raw "4213" measurement values (floats), sorted
            ascending by the time each was recorded — exactly what
            `[v for _, v in fetch_history(...)["points"]]` already is.

    Returns:
        float: Total rain across the series, in the same unit the input
        values were in (millimeters, when fed straight from
        `fetch_history`'s unconverted "4213" points — see
        `_rain_last_24h_mm` below). Always >= 0.0, including when
        `values_ascending` has fewer than two points (nothing to compute
        a delta from yet).
    """
    total = 0.0
    previous = None
    for value in values_ascending:
        if previous is not None:
            delta = value - previous if value >= previous else value
            total += max(0.0, delta)
        previous = value
    return max(0.0, total)


# How long a computed rain-last-24h total stays fresh in the on-disk
# cache before the next request recomputes it — same cadence as
# `common.LATEST_TELEMETRY_CACHE_MS`, since SenseCAP's own underlying
# data only changes that often anyway, so a shorter cache would just
# mean paying for an identical extra `list_telemetry_data` fetch (up to
# HISTORY_RANGES["24h"]'s 600-point cap) for no new information.
_RAIN_LAST_24H_CACHE_ENDPOINT = "rain_last_24h"
_RAIN_LAST_24H_CACHE_MS = common.LATEST_TELEMETRY_CACHE_MS


# --- 24-hour low/high for the dashboard tiles (current_weather.py). ---

# Measurement IDs left out of `extremes_from_list_payload()`'s shared
# all-measurements pass: Wind Direction ("4104") is a compass bearing, so a
# numeric min/max (e.g. 3° and 358° for a steady northerly) is meaningless
# and its tile shows no low/high line at all; Rain Accumulation is computed
# separately in `fetch_daily_extremes()` from the trailing-24h series its
# tile and chart show, not SenseCAP's raw since-reset counter. Mirrors the
# native apps' extremesExcludedMeasurementIDs.
DAILY_EXTREMES_EXCLUDED_IDS = frozenset({"4104", RAIN_ACCUMULATION_MEASUREMENT_ID})

# Record cap for `fetch_daily_extremes()`'s single all-measurements
# request. SenseCAP applies `limit` to the *total* across every
# measurement (verified: limit=600 over 10 measurements returned only ~5
# hours of each), and a station reports about every 5 minutes (288
# readings per measurement per day), so 4000 covers 24 hours for up to 13
# measurements.
DAILY_EXTREMES_LIMIT = 4000

# Span the tiles' low/high line covers, in milliseconds: 24 hours.
DAILY_EXTREMES_SPAN_MS = 24 * 3600 * 1000

# _cache.py "endpoint" key and freshness window for `fetch_daily_summary()`'s
# cached result (ranges plus trends). Cached for the same 5 minutes as
# "latest telemetry" (the cadence SenseCAP refreshes at), so a page view
# doesn't re-fetch ~3,000 history records every time. A different key from
# the old ranges-only "daily_extremes" entry, whose cached body has a
# different shape.
_DAILY_SUMMARY_CACHE_ENDPOINT = "daily_summary"
_DAILY_SUMMARY_CACHE_MS = common.LATEST_TELEMETRY_CACHE_MS

# The 3-hour trend shown on the Temperature and Barometric Pressure tiles
# (e.g. "↗ +1.2 hPa in 3h"). Three hours is the standard barometric
# "pressure tendency" window. Window length, in milliseconds.
TREND_WINDOW_MS = 3 * 3600 * 1000

# How far the reading used as the window's start may be from exactly
# TREND_WINDOW_MS before the newest one, in milliseconds: 45 minutes, so a
# few missed ~5-minute reports don't hide the trend, but a gap of hours
# doesn't pass a 6-hour change off as a 3-hour one.
TREND_TOLERANCE_MS = 45 * 60 * 1000

# The measurements that get a trend line, mapped to the change (raw unit)
# below which they read as steady: Temperature 0.5 °C (about 1 °F),
# Barometric Pressure 70 Pa (0.7 hPa, about 0.02 inHg).
TREND_STEADY_THRESHOLDS = {"4097": 0.5, "4101": 70.0}

# Smallest gap between the feels-like and actual temperature worth showing,
# in °F — below it the line would just repeat the tile's own value.
FEELS_LIKE_MIN_DIFFERENCE_F = 1.0


def extremes_from_list_payload(payload):
    """Each measurement's (min, max) from an all-measurements list_telemetry_data response.

    Args:
        payload: the parsed JSON response of a `list_telemetry_data`
            request made *without* `measurement_id`. Shape:
            data.list = [ [[channel, measurement_id], ...],
                          [[[value, iso_time], ...], ...] ] — one
            values-array per metadata entry, aligned by index. Anything
            not of that shape yields {} rather than raising.

    Returns:
        dict of measurement_id (str) -> [min, max] in SenseCAP's raw unit,
        skipping DAILY_EXTREMES_EXCLUDED_IDS and series with no numeric
        values; two channels reporting the same measurement_id are merged.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    raw_list = data.get("list") if isinstance(data, dict) else None
    if not isinstance(raw_list, list) or len(raw_list) < 2:
        return {}
    metadata, series_lists = raw_list[0], raw_list[1]
    if not isinstance(metadata, list) or not isinstance(series_lists, list):
        return {}

    extremes = {}
    for meta, series in zip(metadata, series_lists):
        if not isinstance(meta, list) or len(meta) < 2 or not isinstance(series, list):
            continue
        measurement_id = str(meta[1])
        if measurement_id in DAILY_EXTREMES_EXCLUDED_IDS:
            continue
        for entry in series:
            value = as_float(entry[0]) if isinstance(entry, list) and entry else None
            if value is None:
                continue
            low_high = extremes.get(measurement_id)
            if low_high is None:
                extremes[measurement_id] = [value, value]
            else:
                low_high[0] = min(low_high[0], value)
                low_high[1] = max(low_high[1], value)
    return extremes


def trend_from_points(points_ascending):
    """The change over the last TREND_WINDOW_MS from one measurement's history.

    Args:
        points_ascending: list of (epoch_ms, value) pairs, ascending by time,
            any number and spacing.

    Returns:
        [from_value, to_value] in the raw unit — the value of the reading
        closest to TREND_WINDOW_MS before the newest one, and the newest
        value — or None if no reading lies within TREND_TOLERANCE_MS of that
        time (too little history, or a gap).
    """
    if not points_ascending:
        return None
    newest_ms, newest_value = points_ascending[-1]
    target_ms = newest_ms - TREND_WINDOW_MS
    best = None
    for point_ms, value in points_ascending[:-1]:
        distance = abs(point_ms - target_ms)
        if distance <= TREND_TOLERANCE_MS and (best is None or distance < best[0]):
            best = (distance, value)
    return None if best is None else [best[1], newest_value]


def trends_from_list_payload(payload):
    """Each trend measurement's 3-hour change from an all-measurements list_telemetry_data response.

    Args:
        payload: the parsed JSON response, the same shape
            `extremes_from_list_payload` takes. Anything else yields {}.

    Returns:
        dict of measurement_id -> [from_value, to_value] (raw unit), for the
        measurements in TREND_STEADY_THRESHOLDS that had enough history
        (see `trend_from_points`). Entries whose time doesn't parse are
        skipped; two channels for one measurement are merged.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    raw_list = data.get("list") if isinstance(data, dict) else None
    if not isinstance(raw_list, list) or len(raw_list) < 2:
        return {}
    metadata, series_lists = raw_list[0], raw_list[1]
    if not isinstance(metadata, list) or not isinstance(series_lists, list):
        return {}

    points_by_id = {}
    for meta, series in zip(metadata, series_lists):
        if not isinstance(meta, list) or len(meta) < 2 or not isinstance(series, list):
            continue
        measurement_id = str(meta[1])
        if measurement_id not in TREND_STEADY_THRESHOLDS:
            continue
        for entry in series:
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            value, epoch_ms = as_float(entry[0]), parse_iso_to_epoch_ms(entry[1])
            if value is not None and epoch_ms is not None:
                points_by_id.setdefault(measurement_id, []).append((epoch_ms, value))

    trends = {}
    for measurement_id, points in points_by_id.items():
        trend = trend_from_points(sorted(points))
        if trend is not None:
            trends[measurement_id] = trend
    return trends


def trend_direction(measurement_id, trend):
    """Classify a trend against its measurement's steady threshold.

    Args:
        measurement_id: the trend's measurement; one without an entry in
            TREND_STEADY_THRESHOLDS uses 0 (any change counts).
        trend: [from_value, to_value] in the raw unit.

    Returns:
        "rising", "falling", or "steady".
    """
    change = trend[1] - trend[0]
    if change == 0 or abs(change) < TREND_STEADY_THRESHOLDS.get(measurement_id, 0):
        return "steady"
    return "rising" if change > 0 else "falling"


def format_trend(measurement_id, trend, unit, units):
    """A trend's display text, e.g. "+1.2 hPa in 3h" or "−0.04 inHg in 3h".

    Both ends are converted to the chosen unit before subtracting (so a
    temperature change carries no +32 offset), with two decimals for inHg
    and one otherwise; a typographic minus, and no sign on a change that
    rounds to zero.

    Args:
        measurement_id: the trend's measurement ("4097" or "4101").
        trend: [from_value, to_value] in the raw unit.
        unit: SenseCAP's raw unit, used if the measurement has no conversion.
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`).

    Returns:
        The formatted string.
    """
    from_value, _ = convert_value(measurement_id, trend[0], unit, units)
    to_value, to_unit = convert_value(measurement_id, trend[1], unit, units)
    decimals = 2 if to_unit == "inHg" else 1
    number = f"{to_value - from_value:+.{decimals}f}"
    if float(number) == 0:
        number = f"{0:.{decimals}f}"
    number = number.replace("-", "\u2212")
    return i18n.tf("{0} in 3h", f"{number} {to_unit}" if to_unit else number)


def _heat_index_f(t, rh):
    """The NWS heat index.

    Args:
        t: air temperature, °F.
        rh: relative humidity, 0–100 %.

    Returns:
        The heat index, °F: NWS's simple formula, or once that reaches 80 °F
        the Rothfusz regression with NWS's low/high-humidity adjustments.
    """
    simple = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094)
    if (simple + t) / 2 < 80:
        return simple
    hi = (-42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
          - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
          + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh)
    if rh < 13 and 80 <= t <= 112:
        hi -= ((13 - rh) / 4) * math.sqrt((17 - abs(t - 95)) / 17)
    elif rh > 85 and 80 <= t <= 87:
        hi += ((rh - 85) / 10) * ((87 - t) / 5)
    return hi


def feels_like_c(air_c, humidity, wind_mps):
    """The "feels like" temperature for the Temperature tile.

    The US National Weather Service's wind chill (at or below 50 °F, wind at
    least 3 mph) or heat index (at or above 80 °F). Mirrors FeelsLike.swift.

    Args:
        air_c: air temperature, °C ("4097"), or None.
        humidity: relative humidity 0–100 % ("4098"), or None (no heat index).
        wind_mps: wind speed, m/s ("4105"), or None (no wind chill).

    Returns:
        The feels-like temperature in °C rounded to 0.1, or None when
        neither formula applies or it's within FEELS_LIKE_MIN_DIFFERENCE_F of
        the actual temperature.
    """
    if air_c is None:
        return None
    temp_f = air_c * 9 / 5 + 32
    feels_f = None
    if temp_f <= 50 and wind_mps is not None:
        wind_mph = wind_mps * 2.236936
        if wind_mph >= 3:
            v = wind_mph ** 0.16
            feels_f = 35.74 + 0.6215 * temp_f - 35.75 * v + 0.4275 * temp_f * v
    elif temp_f >= 80 and humidity is not None:
        feels_f = _heat_index_f(temp_f, humidity)
    if feels_f is None or abs(feels_f - temp_f) < FEELS_LIKE_MIN_DIFFERENCE_F:
        return None
    return round((feels_f - 32) * 5 / 9, 1)


def fetch_daily_extremes(config, device_eui):
    """Each measurement's 24-hour low/high — `fetch_daily_summary`'s "extremes".

    Args:
        config: dict of settings loaded from config.ini.
        device_eui: the SenseCAP device EUI to fetch for.

    Returns:
        dict of measurement_id (str) -> [min, max] in SenseCAP's raw unit.

    Raises:
        common.ApiError: as `fetch_daily_summary` does.
    """
    return fetch_daily_summary(config, device_eui)["extremes"]


def fetch_daily_summary(config, device_eui):
    """Each measurement's lowest/highest value over the last 24 hours, and the 3-hour trends, for the tiles.

    One `list_telemetry_data` request with no `measurement_id` returns every
    measurement's history at once (see `extremes_from_list_payload` and
    `trends_from_list_payload`). Rain
    Accumulation's range instead comes from its trailing-24h totals (the
    series its tile and chart show), which needs its own fetch with 24
    hours of lead-in; if only that second fetch fails, every other range is
    still returned. The result is cached on disk for
    `_DAILY_EXTREMES_CACHE_MS`, in raw units, so a unit-picker change
    re-formats it without a re-fetch.

    Args:
        config: dict of settings loaded from config.ini, forwarded to
            `common.fetch_sensecap`.
        device_eui: the SenseCAP device EUI to fetch for.

    Returns:
        {"extremes": {measurement_id: [min, max]}, "trends":
        {measurement_id: [from, to]}, "wind_rose": `_wind_rose.bin_pairs`
        output, "today": `_records.summarize_day` for local midnight to
        now}, all in SenseCAP's raw unit.
        Measurements with no readings in the window, or in
        DAILY_EXTREMES_EXCLUDED_IDS (other than Rain's separately computed
        range), have no range; only TREND_STEADY_THRESHOLDS' measurements,
        with enough history, have a trend.

    Raises:
        common.ApiError: if the all-measurements request fails (non-200,
            or a SenseCAP application-level error) — left to the caller
            (`current_weather.py`), which just omits the low/high lines.
    """
    query = {"device_eui": device_eui}
    cached = cache.read(_DAILY_SUMMARY_CACHE_ENDPOINT, query)
    if cached is not None:
        _, body = cached
        return json.loads(body)

    now_ms = round(time.time() * 1000)
    start_ms = now_ms - DAILY_EXTREMES_SPAN_MS
    status, body = common.fetch_sensecap(
        "list_telemetry_data",
        {"device_eui": device_eui, "time_start": start_ms, "time_end": now_ms, "limit": DAILY_EXTREMES_LIMIT},
        config,
    )
    if status != 200:
        raise common.ApiError(status, i18n.tf("SenseCAP returned HTTP {0}", status))
    payload = json.loads(body)
    if str(payload.get("code")) != "0":
        raise common.ApiError(502, payload.get("msg") or i18n.t("SenseCAP returned an error"))
    extremes = extremes_from_list_payload(payload)
    summary = {"extremes": extremes, "trends": trends_from_list_payload(payload)}
    # The same 24 hours also feed the Wind Rose card and today's line in the
    # Records card (local midnight always lies inside the last 24 hours).
    # Imported here: both modules import this one.
    import _records
    import _wind_rose
    series = _records.series_by_measurement(payload)
    summary["wind_rose"] = _wind_rose.wind_rose_from_series(series)
    tz_name = config.get("timezone", "UTC")
    midnight_ms, _ = _records.day_bounds_ms(_records.local_today(now_ms / 1000, tz_name), tz_name)
    summary["today"] = _records.summarize_day(series, midnight_ms, now_ms + 1)

    try:
        history = fetch_history(
            config, device_eui, RAIN_ACCUMULATION_MEASUREMENT_ID, "24h", {}, lead_in_ms=RAIN_TRAILING_WINDOW_MS
        )
        totals = [total for _, total in rain_trailing_totals(history, display_start_ms=start_ms)["points"]]
        if totals:
            extremes[RAIN_ACCUMULATION_MEASUREMENT_ID] = [min(totals), max(totals)]
    except Exception:
        pass  # Rain's range is optional — the other tiles still get theirs.

    cache.write(
        _DAILY_SUMMARY_CACHE_ENDPOINT, query, 200, json.dumps(summary).encode("utf-8"), now_ms, _DAILY_SUMMARY_CACHE_MS
    )
    return summary


def _rain_last_24h_mm(config, device_eui, units):
    """Returns the rolling 24-hour rain total for `device_eui`, in mm.

    Cached on disk for `_RAIN_LAST_24H_CACHE_MS` (via `_cache.py`, the
    same mechanism `common.fetch_sensecap_cached` uses for "latest
    telemetry") so that `fetch_current_readings` — called on every
    `current_weather.py`/`current_weather_txt.py` page view — doesn't
    fire a live `list_telemetry_data` request (up to 600 points) on every
    single page load; unlike `fetch_sensecap_cached`, which derives its
    cache-freshness timestamp from the reading's own SenseCAP time, this
    just uses "now" at write time — simpler, and just as correct here
    since what's cached is already a computed total for a 24-hour window
    ending near "now", not a single reading with its own meaningful
    observation time.

    Args:
        config: dict of settings loaded from config.ini, forwarded to
            `fetch_history`.
        device_eui: the SenseCAP device EUI to compute the total for.
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`); forwarded to
            `fetch_history` for consistency, though it has no actual
            effect on this measurement's output (RAIN_ACCUMULATION_MEASUREMENT_ID
            has no entry in MEASUREMENT_UNIT_CATEGORY, so `fetch_history`
            never converts its values out of SenseCAP's raw mm).

    Returns:
        float: Rain accumulated over the trailing 24 hours, in
        millimeters, always >= 0.0.

    Raises:
        common.ApiError: Whatever `fetch_history` itself raises on a
            SenseCAP request/parse failure — left to propagate rather
            than caught here, so the caller (`fetch_current_readings`)
            can decide how to degrade.
    """
    query = {"device_eui": device_eui}
    cached = cache.read(_RAIN_LAST_24H_CACHE_ENDPOINT, query)
    if cached is not None:
        _, body = cached
        return json.loads(body)["total_mm"]

    history = fetch_history(config, device_eui, RAIN_ACCUMULATION_MEASUREMENT_ID, "24h", units)
    total_mm = rolling_rain_total_mm([value for _, value in history["points"]])

    body = json.dumps({"total_mm": total_mm}).encode("utf-8")
    cache.write(_RAIN_LAST_24H_CACHE_ENDPOINT, query, 200, body, round(time.time() * 1000), _RAIN_LAST_24H_CACHE_MS)
    return total_mm
