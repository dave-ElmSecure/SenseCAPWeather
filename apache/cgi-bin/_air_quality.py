#!/usr/bin/env python3
"""Open-Meteo Air Quality API (https://open-meteo.com/en/docs/air-quality-api)
— free, no API key or account needed, global coverage.

SenseCAP has no air-quality sensor data for this device (no CO2/PM2.5/etc.
probe attached) — so, like the NWS forecast, the Air Quality tile (and its
history chart) on current_weather.py pulls from an external, location-based
source instead, using the same [location] coordinates as the forecast.
"""
import datetime
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

import _cache as cache
from _common import ApiError
import _i18n as i18n

# Open-Meteo air-quality API base URL used by every request in this module.
API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
# Cache key namespace for this module's "current" AQI lookups, passed to
# `_cache.read`/`_cache.write` as the `endpoint` argument.
CACHE_ENDPOINT = "open_meteo_current_air_quality"
# Open-Meteo's "current" AQI is bucketed to the hour (its own reported
# `time` only changes once an hour) — a live re-fetch inside that same hour
# would just return identical data, so cache it exactly like SenseCAP's
# view_latest_telemetry_data (see fetch_sensecap_cached() in _common.py).
# Expressed in milliseconds: 1 hour.
CURRENT_CACHE_MS = 60 * 60 * 1000

# (max AQI for this tier, severity, label) — U.S. EPA Air Quality Index
# categories. Severities beyond "critical" don't exist in the shared status
# palette (same collapsing current_weather.py's UV risk tiers do), so
# Unhealthy/Very Unhealthy/Hazardous all render as "critical" but keep
# their own distinct label text. Checked in ascending `max_aqi` order;
# first tier whose bound isn't exceeded wins (see aqi_tier() below). Any
# AQI above the highest listed bound (300) falls through to "Hazardous".
_AQI_TIERS = [
    (50, "good", "Good"),
    (100, "warning", "Moderate"),
    (150, "serious", "Unhealthy for Sensitive Groups"),
    (200, "critical", "Unhealthy"),
    (300, "critical", "Very Unhealthy"),
]


def aqi_tier(aqi):
    """Classify a U.S. AQI value into its EPA severity tier and label.

    Args:
        aqi: U.S. Air Quality Index value; valid range is 0 and up (values
            above 300 are all classified as "Hazardous").

    Returns:
        A `(severity, label)` tuple — severity is one of "good", "warning",
        "serious", "critical" (used to color the reading in the UI); label
        is the matching EPA category name (e.g. "Moderate", "Hazardous"),
        in the visitor's language.
    """
    for max_aqi, severity, label in _AQI_TIERS:
        if aqi <= max_aqi:
            return severity, i18n.t(label)
    return "critical", i18n.t("Hazardous")


def _fetch_raw(query):
    """GETs `query` from Open-Meteo, returning (status, body_bytes).

    Args:
        query: dict of query parameters to send to the Open-Meteo
            air-quality API (e.g. latitude/longitude/current/hourly params).

    Returns:
        A `(status, body_bytes)` tuple with the raw HTTP status and
        response body.

    Raises:
        ApiError: with status matching Open-Meteo's own HTTP error status
            if it responds with a non-2xx status, 504 if the request times
            out, or 502 if Open-Meteo can't be reached at all.
    """
    request = urllib.request.Request(f"{API_URL}?{urllib.parse.urlencode(query)}", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        raise ApiError(exc.code, i18n.tf("Open-Meteo returned HTTP {0}", exc.code)) from exc
    except TimeoutError as exc:
        raise ApiError(504, i18n.t("Timed out waiting for Open-Meteo")) from exc
    except urllib.error.URLError as exc:
        raise ApiError(502, i18n.tf("Could not reach Open-Meteo: {0}", exc.reason)) from exc


def _fetch(query):
    """Fetch `query` from Open-Meteo and parse the JSON response body.

    Args:
        query: dict of query parameters to send (see `_fetch_raw`).

    Returns:
        The parsed JSON response body (dict).
    """
    _, body = _fetch_raw(query)
    return json.loads(body)


def _current_freshness_ms(data):
    """The timestamp the "current" response's own hour-bucket represents —
    mirrors _common.py's _latest_reading_time_ms(): freshness is judged from
    *the data's own timestamp*, not from when we happened to fetch it.

    Args:
        data: parsed JSON body of an Open-Meteo "current" air-quality
            response.

    Returns:
        Epoch time in whole milliseconds (int) for the response's
        `current.time` field, or None if that field is missing or
        unparseable.
    """
    iso_time = (data.get("current") or {}).get("time")
    if not iso_time:
        return None
    try:
        dt = datetime.datetime.fromisoformat(iso_time).replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    return round(dt.timestamp() * 1000)


def get_air_quality(lat, lon):
    """Fetch the current AQI/PM reading for a coordinate.

    Cached (see CACHE_ENDPOINT/CURRENT_CACHE_MS above) — the forecast and
    history functions below deliberately aren't: like SenseCAP's
    list_telemetry_data/aggregate_chart_points, they're multi-point time
    series with no single "the data" timestamp to judge staleness by the
    same way (and the NWS forecast this sits alongside on the page was
    never cached either).

    Args:
        lat: station latitude, decimal degrees.
        lon: station longitude, decimal degrees.

    Returns:
        {"aqi", "pm2_5", "pm10", "time"} — the current U.S. AQI value,
        PM2.5/PM10 concentrations (µg/m³, may be None if Open-Meteo doesn't
        report them), and the ISO-8601 timestamp the reading represents.

    Raises:
        ApiError: status 502 if Open-Meteo's response has no AQI value for
            this location, plus whatever `_fetch_raw` itself may raise.
    """
    query = {"latitude": lat, "longitude": lon, "current": "us_aqi,pm2_5,pm10"}

    cached = cache.read(CACHE_ENDPOINT, query)
    if cached is not None:
        _, body = cached
        data = json.loads(body)
    else:
        status, body = _fetch_raw(query)
        data = json.loads(body)
        cache.write(CACHE_ENDPOINT, query, status, body, _current_freshness_ms(data), CURRENT_CACHE_MS)

    current = data.get("current") or {}
    aqi = current.get("us_aqi")
    if aqi is None:
        raise ApiError(502, i18n.t("Open-Meteo did not return an AQI value for this location"))

    return {
        "aqi": aqi,
        "pm2_5": current.get("pm2_5"),
        "pm10": current.get("pm10"),
        "time": current.get("time"),
    }


# range key -> (span in milliseconds, `past_days` to request). past_days is
# padded a day beyond the span so the [now - span, now] window is always
# fully covered regardless of where "now" falls within Open-Meteo's own
# day-boundary bucketing; results are then trimmed to the exact window.
# Valid keys are exactly "24h", "7d", "30d" — anything else is rejected by
# get_air_quality_history() below.
HISTORY_RANGES = {
    "24h": (24 * 3600 * 1000, 2),
    "7d": (7 * 24 * 3600 * 1000, 8),
    "30d": (30 * 24 * 3600 * 1000, 31),
}


def get_air_quality_history(lat, lon, range_key):
    """Fetch a preset-range AQI history series for a coordinate.

    Returns {"label", "unit", "points": [[epoch_ms, aqi], ...]} — same
    shape as _weather_readings.fetch_history(), so the chart on
    current_weather.py can render either with the same JS.

    Args:
        lat: station latitude, decimal degrees.
        lon: station longitude, decimal degrees.
        range_key: preset lookback window; must be one of the keys in
            `HISTORY_RANGES` ("24h", "7d", "30d").

    Returns:
        {"label": "Air Quality", "unit": "AQI", "points": [[epoch_ms, aqi], ...]},
        points sorted ascending by time and trimmed to exactly the
        requested window.

    Raises:
        ApiError: status 400 if `range_key` isn't a recognized preset,
            plus whatever `_fetch`/`_fetch_raw` itself may raise.
    """
    window = HISTORY_RANGES.get(range_key)
    if not window:
        raise ApiError(400, f"Invalid range '{range_key}' (expected one of: {', '.join(HISTORY_RANGES)})")
    span_ms, past_days = window

    data = _fetch({
        "latitude": lat,
        "longitude": lon,
        "hourly": "us_aqi",
        "past_days": past_days,
        "forecast_days": 1,  # ensures "today" is covered; trimmed to `now` below anyway
        "timezone": "UTC",
    })

    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    values = hourly.get("us_aqi") or []

    now_ms = round(time.time() * 1000)
    start_ms = now_ms - span_ms

    points = []
    for iso_time, value in zip(times, values):
        if value is None:
            continue
        try:
            # Open-Meteo returns naive "wall clock in the requested
            # timezone" strings (no offset) — since we requested UTC, treat
            # them as UTC directly.
            dt = datetime.datetime.fromisoformat(iso_time).replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
        point_ms = round(dt.timestamp() * 1000)
        if start_ms <= point_ms <= now_ms:
            points.append([point_ms, value])

    return {"label": i18n.t("Air Quality"), "unit": i18n.t("AQI"), "points": points}


def get_air_quality_forecast(lat, lon, tz_name="UTC"):
    """Fetch a 7-day AQI forecast, both hourly and daily-max, for a coordinate.

    Open-Meteo's AQI forecast horizon (~4-5 days) is shorter than NWS's
    7-day forecast — days beyond it just aren't present in either dict, so
    callers should treat a missing key as "no AQI forecast for this period"
    and simply omit it, not as an error. `daily` buckets by calendar date in
    `tz_name` (the station's configured timezone), matching how a person
    thinks of "today"/"tomorrow", not by UTC date.

    Args:
        lat: station latitude, decimal degrees.
        lon: station longitude, decimal degrees.
        tz_name: IANA timezone name used to bucket the `daily` max values by
            local calendar date; falls back to UTC if the name is
            invalid/unknown. Defaults to "UTC".

    Returns:
        {"hourly": {epoch_hour_ms: aqi}, "daily": {"YYYY-MM-DD": max_aqi}}
        for use alongside the NWS forecast on current_weather.py.
    """
    data = _fetch({
        "latitude": lat,
        "longitude": lon,
        "hourly": "us_aqi",
        "forecast_days": 7,
        "timezone": "UTC",
    })
    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    values = hourly.get("us_aqi") or []

    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = datetime.timezone.utc

    hourly_by_epoch = {}
    daily_max = {}
    for iso_time, value in zip(times, values):
        if value is None:
            continue
        try:
            dt = datetime.datetime.fromisoformat(iso_time).replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
        hourly_by_epoch[round(dt.timestamp() * 1000)] = value
        local_date = dt.astimezone(tz).date().isoformat()
        daily_max[local_date] = max(daily_max.get(local_date, value), value)

    return {"hourly": hourly_by_epoch, "daily": daily_max}


def nearest_hourly_aqi(hourly_by_epoch, epoch_ms, tolerance_ms=30 * 60 * 1000):
    """Looks up the AQI for the hour nearest `epoch_ms`, within `tolerance_ms`
    (handles the NWS and Open-Meteo hourly grids not landing on the exact
    same minute).

    Args:
        hourly_by_epoch: {epoch_hour_ms: aqi} dict, as returned in
            `get_air_quality_forecast()`'s "hourly" key.
        epoch_ms: target timestamp (epoch milliseconds) to find the nearest
            AQI reading for — typically an NWS forecast period's start time.
        tolerance_ms: maximum allowed distance, in milliseconds, between
            `epoch_ms` and the nearest available hourly timestamp before
            giving up and returning None. Defaults to 30 minutes
            (`30 * 60 * 1000`).

    Returns:
        The AQI value for the closest hour within `tolerance_ms`, or None
        if nothing is close enough (including when `hourly_by_epoch` is
        empty).
    """
    if epoch_ms in hourly_by_epoch:
        return hourly_by_epoch[epoch_ms]
    best = None
    best_delta = tolerance_ms + 1
    for candidate_ms, value in hourly_by_epoch.items():
        delta = abs(candidate_ms - epoch_ms)
        if delta < best_delta:
            best, best_delta = value, delta
    return best if best_delta <= tolerance_ms else None
