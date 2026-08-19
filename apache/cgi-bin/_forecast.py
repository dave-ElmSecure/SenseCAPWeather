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

# Base URL for every National Weather Service API call in this module.
API_ROOT = "https://api.weather.gov"
# NWS asks API consumers to identify themselves; this is intentionally
# generic since the app has no fixed public URL/contact to point at.
USER_AGENT = "WeatherStationApp/1.0 (self-hosted personal weather dashboard)"


def _fetch_json(url):
    """GET one NWS URL and parse its GeoJSON response body.

    Args:
        url: full https://api.weather.gov/... URL to fetch.

    Returns:
        The parsed JSON body (a dict/list per Python's `json.loads`).

    Raises:
        ApiError: with status matching NWS's own HTTP error status if NWS
            responds with a non-2xx status, 504 if the request times out, or
            502 if NWS can't be reached at all.
    """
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
    """Resolve a coordinate to its NWS forecast-grid URLs.

    NWS forecasts are served per grid cell, not raw lat/lon — /points maps
    a coordinate to its office + grid forecast URLs.

    Args:
        lat: station latitude, decimal degrees.
        lon: station longitude, decimal degrees.

    Returns:
        A `(forecast_url, hourly_url)` tuple: the daily (period-based) and
        hourly forecast URLs for this coordinate's grid cell.

    Raises:
        ApiError: status 502 if NWS's /points response is missing either
            URL (e.g. the coordinate falls outside NWS's US-only coverage
            area), plus whatever `_fetch_json` itself may raise.
    """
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
    """Map an NWS shortForecast string to a weather-icon key.

    Args:
        short_forecast: NWS's free-text summary for a forecast period (e.g.
            "Chance Showers And Thunderstorms"), or None/empty.
        is_daytime: whether this period is a daytime period, per NWS's own
            `isDaytime` flag; used to pick between the day and night variant
            of an icon (e.g. "cloud" vs "cloud-moon") when the condition
            text itself doesn't disambiguate.

    Returns:
        An icon key understood by `_weather_icons.render_icon` — one of the
        keyword-matched keys in `_ICON_KEYWORDS`, "cloud"/"cloud-moon" for
        cloudy/overcast text, "cloud-sun"/"cloud-moon" for partly-cloudy
        text, or the plain "sun"/"moon" fallback when nothing else matches.
    """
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
    """Format an NWS period's ISO-8601 start time as a local "HH:MM" label.

    Args:
        iso_time: ISO-8601 timestamp string (as returned by NWS), or
            anything that fails to parse (None, malformed string) — handled
            gracefully.
        tz_name: IANA timezone name (e.g. "America/Los_Angeles") to convert
            into; falls back to UTC if the name is invalid/unknown.

    Returns:
        A "HH:MM" 24-hour local-time string, or "—" if `iso_time` couldn't
        be parsed.
    """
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
    """Format an NWS period's ISO-8601 start time as a day label.

    Args:
        iso_time: ISO-8601 timestamp string (as returned by NWS), or
            anything that fails to parse (None, malformed string) — handled
            gracefully.
        tz_name: IANA timezone name (e.g. "America/Los_Angeles") used both
            to convert `iso_time` and to determine "today"'s date; falls
            back to UTC if the name is invalid/unknown.

    Returns:
        "Today" or "Tomorrow" when the local date matches, otherwise a
        3-letter weekday abbreviation (e.g. "Wed"); "—" if `iso_time`
        couldn't be parsed.
    """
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
    """Fetch the next `hours` hourly forecast periods for a coordinate.

    Args:
        lat: station latitude, decimal degrees.
        lon: station longitude, decimal degrees.
        hours: how many upcoming hourly periods to return; must be a
            non-negative int. Defaults to 24. NWS may return fewer than
            requested if it doesn't have that many periods available.

    Returns:
        Up to `hours` entries: {time (ISO), temperature, unit, icon_key,
        short_forecast, pop (precip % or None), wind_speed (NWS's own text,
        e.g. "10 mph", or None), wind_direction (16-point compass label,
        e.g. "NW", or None), wind_gust (NWS's own text, or None if NWS
        didn't report a gust for this period)}, already in chronological order.
    """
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
            "wind_speed": p.get("windSpeed"),
            "wind_direction": p.get("windDirection"),
            "wind_gust": p.get("windGust"),
        }
        for p in periods
    ]


def get_daily_forecast(lat, lon, days=7):
    """Fetch the next `days` calendar days of daily (high/low) forecast for a coordinate.

    Args:
        lat: station latitude, decimal degrees.
        lon: station longitude, decimal degrees.
        days: how many upcoming calendar dates to return; must be a
            non-negative int. Defaults to 7. NWS may return fewer than
            requested if it doesn't have that many periods available.

    Returns:
        Up to `days` entries: {date (ISO), high, low, unit, icon_key,
        short_forecast, wind_speed, wind_direction, wind_gust}, one per
        calendar date, pairing NWS's day/night periods. The wind fields
        (NWS's own text, e.g. "10 mph"/"NW", or None if unreported) follow
        the same day-period-wins-ties priority as icon_key/short_forecast below.
    """
    forecast_url, _ = _grid_urls(lat, lon)
    data = _fetch_json(forecast_url)
    periods = data.get("properties", {}).get("periods", [])

    # NWS returns one period per day-half (e.g. "Tuesday" then "Tuesday
    # Night"); fold each pair into a single per-date bucket keyed by
    # calendar date, preserving first-seen order in `order`.
    by_date = {}
    order = []
    for p in periods:
        start = p.get("startTime", "")
        date_key = start[:10]  # YYYY-MM-DD
        if date_key not in by_date:
            by_date[date_key] = {
                "date": start, "high": None, "low": None, "unit": "F", "icon_key": None, "short_forecast": "",
                "wind_speed": None, "wind_direction": None, "wind_gust": None,
            }
            order.append(date_key)
        bucket = by_date[date_key]
        temp = p.get("temperature")
        if p.get("isDaytime"):
            bucket["high"] = temp
            bucket["unit"] = p.get("temperatureUnit", bucket["unit"])
            bucket["icon_key"] = _condition_icon(p.get("shortForecast"), True)
            bucket["short_forecast"] = p.get("shortForecast", "")
            bucket["wind_speed"] = p.get("windSpeed")
            bucket["wind_direction"] = p.get("windDirection")
            bucket["wind_gust"] = p.get("windGust")
        else:
            bucket["low"] = temp
            if bucket["icon_key"] is None:  # only night data so far (e.g. "Tonight" as the first period)
                bucket["unit"] = p.get("temperatureUnit", bucket["unit"])
                bucket["icon_key"] = _condition_icon(p.get("shortForecast"), False)
                bucket["short_forecast"] = p.get("shortForecast", "")
                bucket["wind_speed"] = p.get("windSpeed")
                bucket["wind_direction"] = p.get("windDirection")
                bucket["wind_gust"] = p.get("windGust")

    return [by_date[date_key] for date_key in order[:days]]
