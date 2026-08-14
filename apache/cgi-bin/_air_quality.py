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

API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
CACHE_ENDPOINT = "open_meteo_current_air_quality"
# Open-Meteo's "current" AQI is bucketed to the hour (its own reported
# `time` only changes once an hour) — a live re-fetch inside that same hour
# would just return identical data, so cache it exactly like SenseCAP's
# view_latest_telemetry_data (see fetch_sensecap_cached() in _common.py).
CURRENT_CACHE_MS = 60 * 60 * 1000

# (max AQI for this tier, severity, label) — U.S. EPA Air Quality Index
# categories. Severities beyond "critical" don't exist in the shared status
# palette (same collapsing current_weather.py's UV risk tiers do), so
# Unhealthy/Very Unhealthy/Hazardous all render as "critical" but keep
# their own distinct label text.
_AQI_TIERS = [
    (50, "good", "Good"),
    (100, "warning", "Moderate"),
    (150, "serious", "Unhealthy for Sensitive Groups"),
    (200, "critical", "Unhealthy"),
    (300, "critical", "Very Unhealthy"),
]


def aqi_tier(aqi):
    for max_aqi, severity, label in _AQI_TIERS:
        if aqi <= max_aqi:
            return severity, label
    return "critical", "Hazardous"


def _fetch_raw(query):
    """GETs `query` from Open-Meteo, returning (status, body_bytes)."""
    request = urllib.request.Request(f"{API_URL}?{urllib.parse.urlencode(query)}", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        raise ApiError(exc.code, f"Open-Meteo returned HTTP {exc.code}") from exc
    except TimeoutError as exc:
        raise ApiError(504, "Timed out waiting for Open-Meteo") from exc
    except urllib.error.URLError as exc:
        raise ApiError(502, f"Could not reach Open-Meteo: {exc.reason}") from exc


def _fetch(query):
    _, body = _fetch_raw(query)
    return json.loads(body)


def _current_freshness_ms(data):
    """The timestamp the "current" response's own hour-bucket represents —
    mirrors _common.py's _latest_reading_time_ms(): freshness is judged from
    *the data's own timestamp*, not from when we happened to fetch it."""
    iso_time = (data.get("current") or {}).get("time")
    if not iso_time:
        return None
    try:
        dt = datetime.datetime.fromisoformat(iso_time).replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    return round(dt.timestamp() * 1000)


def get_air_quality(lat, lon):
    """Returns {"aqi", "pm2_5", "pm10", "time"}. Raises ApiError on failure.

    Cached (see CACHE_ENDPOINT/CURRENT_CACHE_MS above) — the forecast and
    history functions below deliberately aren't: like SenseCAP's
    list_telemetry_data/aggregate_chart_points, they're multi-point time
    series with no single "the data" timestamp to judge staleness by the
    same way (and the NWS forecast this sits alongside on the page was
    never cached either).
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
        raise ApiError(502, "Open-Meteo did not return an AQI value for this location")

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
HISTORY_RANGES = {
    "24h": (24 * 3600 * 1000, 2),
    "7d": (7 * 24 * 3600 * 1000, 8),
    "30d": (30 * 24 * 3600 * 1000, 31),
}


def get_air_quality_history(lat, lon, range_key):
    """Returns {"label", "unit", "points": [[epoch_ms, aqi], ...]} — same
    shape as _weather_readings.fetch_history(), so the chart on
    current_weather.py can render either with the same JS. Raises ApiError
    on failure."""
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

    return {"label": "Air Quality", "unit": "AQI", "points": points}


def get_air_quality_forecast(lat, lon, tz_name="UTC"):
    """Returns {"hourly": {epoch_hour_ms: aqi}, "daily": {"YYYY-MM-DD": max_aqi}}
    for use alongside the NWS forecast on current_weather.py.

    Open-Meteo's AQI forecast horizon (~4-5 days) is shorter than NWS's
    7-day forecast — days beyond it just aren't present in either dict, so
    callers should treat a missing key as "no AQI forecast for this period"
    and simply omit it, not as an error. `daily` buckets by calendar date in
    `tz_name` (the station's configured timezone), matching how a person
    thinks of "today"/"tomorrow", not by UTC date.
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
    same minute). Returns None if nothing is close enough."""
    if epoch_ms in hourly_by_epoch:
        return hourly_by_epoch[epoch_ms]
    best = None
    best_delta = tolerance_ms + 1
    for candidate_ms, value in hourly_by_epoch.items():
        delta = abs(candidate_ms - epoch_ms)
        if delta < best_delta:
            best, best_delta = value, delta
    return best if best_delta <= tolerance_ms else None
