#!/usr/bin/env python3
"""National Weather Service (api.weather.gov) forecast fetching.

SenseCAP only reports the device's own sensor readings — it has no forecast
API, and no concept of the station's location — so the forecast section on
current_weather.py pulls from NWS instead, using the station coordinates
configured in config.ini's [location] section. Free, no API key, US-only.
"""
import datetime
import json
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

from _common import ApiError

API_ROOT = "https://api.weather.gov"
# NWS asks API consumers to identify themselves; this is intentionally
# generic since the app has no fixed public URL/contact to point at.
USER_AGENT = "WeatherStationApp/1.0 (self-hosted personal weather dashboard)"


def _fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/geo+json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise ApiError(exc.code, f"National Weather Service returned HTTP {exc.code}") from exc
    except TimeoutError as exc:
        raise ApiError(504, "Timed out waiting for the National Weather Service") from exc
    except urllib.error.URLError as exc:
        raise ApiError(502, f"Could not reach the National Weather Service: {exc.reason}") from exc


def _grid_urls(lat, lon):
    """NWS forecasts are served per grid cell, not raw lat/lon — /points maps
    a coordinate to its office + grid forecast URLs."""
    data = _fetch_json(f"{API_ROOT}/points/{lat},{lon}")
    props = data.get("properties", {})
    forecast_url = props.get("forecast")
    hourly_url = props.get("forecastHourly")
    if not forecast_url or not hourly_url:
        raise ApiError(502, "National Weather Service did not return forecast URLs for this location")
    return forecast_url, hourly_url


# shortForecast keyword -> icon key (see _weather_icons.py). Checked in order;
# first match wins. Anything unmatched falls back to sun/moon/cloud below.
_ICON_KEYWORDS = [
    (("thunderstorm", "tstorm"), "storm"),
    (("snow", "sleet", "flurries", "blizzard", "ice"), "snow"),
    (("rain", "showers", "drizzle"), "rain"),
    (("fog", "haze", "mist", "smoke"), "fog"),
]


def _condition_icon(short_forecast, is_daytime):
    text = (short_forecast or "").lower()
    for keywords, icon in _ICON_KEYWORDS:
        if any(k in text for k in keywords):
            return icon
    if "cloudy" in text or "overcast" in text:
        return "cloud" if is_daytime else "cloud-moon"
    if "partly" in text or "mostly sunny" in text or "mostly clear" in text:
        return "cloud-sun" if is_daytime else "cloud-moon"
    return "sun" if is_daytime else "moon"


def format_hour_label(iso_time, tz_name):
    try:
        dt = datetime.datetime.fromisoformat(iso_time)
    except (TypeError, ValueError):
        return "—"
    try:
        local_dt = dt.astimezone(ZoneInfo(tz_name))
    except Exception:
        local_dt = dt.astimezone(datetime.timezone.utc)
    return local_dt.strftime("%H:%M")


def format_day_label(iso_time, tz_name):
    try:
        dt = datetime.datetime.fromisoformat(iso_time)
    except (TypeError, ValueError):
        return "—"
    try:
        local_dt = dt.astimezone(ZoneInfo(tz_name))
        today = datetime.datetime.now(ZoneInfo(tz_name)).date()
    except Exception:
        local_dt = dt.astimezone(datetime.timezone.utc)
        today = datetime.datetime.now(datetime.timezone.utc).date()
    d = local_dt.date()
    if d == today:
        return "Today"
    if d == today + datetime.timedelta(days=1):
        return "Tomorrow"
    return local_dt.strftime("%a")


def get_hourly_forecast(lat, lon, hours=24):
    """Returns up to `hours` entries: {time (ISO), temperature, unit, icon_key,
    short_forecast, pop (precip % or None)}, already in chronological order."""
    _, hourly_url = _grid_urls(lat, lon)
    data = _fetch_json(hourly_url)
    periods = data.get("properties", {}).get("periods", [])[:hours]
    return [
        {
            "time": p.get("startTime"),
            "temperature": p.get("temperature"),
            "unit": p.get("temperatureUnit", "F"),
            "icon_key": _condition_icon(p.get("shortForecast"), p.get("isDaytime", True)),
            "short_forecast": p.get("shortForecast", ""),
            "pop": (p.get("probabilityOfPrecipitation") or {}).get("value"),
        }
        for p in periods
    ]


def get_daily_forecast(lat, lon, days=7):
    """Returns up to `days` entries: {date (ISO), high, low, unit, icon_key,
    short_forecast}, one per calendar date, pairing NWS's day/night periods."""
    forecast_url, _ = _grid_urls(lat, lon)
    data = _fetch_json(forecast_url)
    periods = data.get("properties", {}).get("periods", [])

    by_date = {}
    order = []
    for p in periods:
        start = p.get("startTime", "")
        date_key = start[:10]  # YYYY-MM-DD
        if date_key not in by_date:
            by_date[date_key] = {"date": start, "high": None, "low": None, "unit": "F", "icon_key": None, "short_forecast": ""}
            order.append(date_key)
        bucket = by_date[date_key]
        temp = p.get("temperature")
        if p.get("isDaytime"):
            bucket["high"] = temp
            bucket["unit"] = p.get("temperatureUnit", bucket["unit"])
            bucket["icon_key"] = _condition_icon(p.get("shortForecast"), True)
            bucket["short_forecast"] = p.get("shortForecast", "")
        else:
            bucket["low"] = temp
            if bucket["icon_key"] is None:  # only night data so far (e.g. "Tonight" as the first period)
                bucket["unit"] = p.get("temperatureUnit", bucket["unit"])
                bucket["icon_key"] = _condition_icon(p.get("shortForecast"), False)
                bucket["short_forecast"] = p.get("shortForecast", "")

    return [by_date[date_key] for date_key in order[:days]]
