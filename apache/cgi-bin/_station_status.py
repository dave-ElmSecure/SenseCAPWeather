"""The station's own health — SenseCAP's view_device_running_status — and
the dashboard warnings derived from it.

Feeds current_weather.py's (and current_weather_txt.py's) warning banner:
"no new readings since …" when the newest reading is stale, "offline" when
SenseCAP reports the station offline, and "battery low". Mirrors the
native apps' StationStatus.swift / StationStatus.cs.
"""

import base64
import json
import time
import urllib.error
import urllib.request

import _cache as cache
import _i18n as i18n
from _common import ApiError

# `_cache.read`/`_cache.write` endpoint key for the cached status. Fixed string.
CACHE_ENDPOINT = "sensecap_station_status"

# How long a fetched status is reused, in milliseconds: 5 minutes, the same
# cadence SenseCAP itself refreshes readings at.
CACHE_MS = 5 * 60 * 1000

# Smallest staleness threshold, in milliseconds: 30 minutes (six missed
# reports at the usual 5-minute interval). See `stale_threshold_ms`.
MIN_STALE_MS = 30 * 60 * 1000

# How many report intervals a reading may be overdue before it's stale, for
# a station that reports less often than every 10 minutes.
STALE_REPORT_INTERVALS = 3


def parse_station_status(payload):
    """Parse a view_device_running_status response into a status dict.

    Args:
        payload: the parsed JSON body. Shape: {"code": "0", "data":
            [{"online_status": 1, "battery_status": 1, "battery_digit": 100,
            "report_frequency": 5, ...}]} — online_status 1 = online,
            battery_status 0 = low, report_frequency in minutes (-1 or 0
            when unknown).

    Returns:
        {"online": bool, "battery_low": bool, "battery_percent": int or None,
        "report_interval_minutes": int or None} for the first device.

    Raises:
        ApiError: 502 on a non-"0" code or an unexpected shape (including no
            device entry).
    """
    if not isinstance(payload, dict):
        raise ApiError(502, i18n.t("Unexpected SenseCAP status response"))
    if str(payload.get("code")) != "0":
        raise ApiError(502, payload.get("msg") or i18n.t("SenseCAP returned an error"))
    devices = payload.get("data")
    if not isinstance(devices, list) or not devices or not isinstance(devices[0], dict):
        raise ApiError(502, i18n.t("SenseCAP returned no status for this device"))
    device = devices[0]

    def as_int(name):
        """The device field `name` as an int, or None if absent/non-numeric."""
        value = device.get(name)
        return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    frequency = as_int("report_frequency") or 0
    return {
        "online": as_int("online_status") != 0,
        "battery_low": as_int("battery_status") == 0,
        "battery_percent": as_int("battery_digit"),
        "report_interval_minutes": frequency if frequency > 0 else None,
    }


def _fetch_raw(device_eui, config):
    """POST to SenseCAP's view_device_running_status endpoint.

    Args:
        device_eui: the station's device EUI.
        config: dict from config.ini; needs `host`, `api_id`, `api_key`.

    Returns:
        (status, body_bytes), for success and HTTP error statuses alike.

    Raises:
        ApiError: 504 on a timeout, 502 if SenseCAP can't be reached.
    """
    url = f"{config['host']}/view_device_running_status"
    body = json.dumps({"device_euis": [device_eui]}).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    credentials = f"{config['api_id']}:{config['api_key']}".encode("utf-8")
    request.add_header("Authorization", "Basic " + base64.b64encode(credentials).decode("ascii"))
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except TimeoutError as exc:
        raise ApiError(504, i18n.t("Timed out waiting for the SenseCAP API")) from exc
    except urllib.error.URLError as exc:
        raise ApiError(502, i18n.tf("Could not reach the SenseCAP API: {0}", exc.reason)) from exc


def fetch_station_status(device_eui, config):
    """The station's SenseCAP status, cached for CACHE_MS.

    Args:
        device_eui: the station's device EUI.
        config: dict from config.ini (see `_fetch_raw`).

    Returns:
        The `parse_station_status` dict.

    Raises:
        ApiError: on any request or parse failure (callers treat the status
            as optional and just skip the offline/battery warnings).
    """
    query = {"device_eui": device_eui}
    cached = cache.read(CACHE_ENDPOINT, query)
    if cached is not None:
        return json.loads(cached[1])
    status, body = _fetch_raw(device_eui, config)
    if status != 200:
        raise ApiError(status, i18n.tf("SenseCAP returned HTTP {0}", status))
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise ApiError(502, i18n.t("Unexpected SenseCAP status response")) from exc
    result = parse_station_status(payload)
    cache.write(CACHE_ENDPOINT, query, 200, json.dumps(result).encode("utf-8"), round(time.time() * 1000), CACHE_MS)
    return result


def stale_threshold_ms(status):
    """How old the newest reading may get before the page warns.

    Args:
        status: a `parse_station_status` dict, or None if unknown.

    Returns:
        Milliseconds: MIN_STALE_MS, or STALE_REPORT_INTERVALS report
        intervals if that's longer.
    """
    interval = (status or {}).get("report_interval_minutes") or 0
    return max(MIN_STALE_MS, STALE_REPORT_INTERVALS * interval * 60 * 1000)


def station_warnings(latest_ms, status, now_ms):
    """The warnings to show right now.

    Args:
        latest_ms: epoch ms of the newest reading, or None if none (no
            staleness warning then).
        status: a `parse_station_status` dict, or None if that fetch failed
            (no offline/battery warnings then).
        now_ms: the current epoch ms.

    Returns:
        A list of dicts, staleness/offline first: {"kind": "stale",
        "since_ms": int}, {"kind": "offline"}, and/or {"kind":
        "battery_low", "percent": int or None}. "offline" is only raised
        when the readings aren't already stale, so the two never both show.
    """
    warnings = []
    if latest_ms is not None and now_ms - latest_ms > stale_threshold_ms(status):
        warnings.append({"kind": "stale", "since_ms": latest_ms})
    elif status is not None and not status.get("online", True):
        warnings.append({"kind": "offline"})
    if status is not None and status.get("battery_low"):
        warnings.append({"kind": "battery_low", "percent": status.get("battery_percent")})
    return warnings


def _ago_text(elapsed_ms):
    """A short "how long ago" phrase.

    Args:
        elapsed_ms: elapsed time in ms (>= 0).

    Returns:
        e.g. "45 min", "2 hr, 10 min", or "3 days, 4 hr".
    """
    minutes = int(elapsed_ms // 60000)
    days, rem = divmod(minutes, 1440)
    hours, mins = divmod(rem, 60)
    if days:
        return i18n.tf("{0} day, {1} hr" if days == 1 else "{0} days, {1} hr", days, hours)
    if hours:
        return i18n.tf("{0} hr, {1} min", hours, mins)
    return i18n.tf("{0} min", mins)


def warning_message(warning, now_ms, since_text=""):
    """Human-readable text for one warning.

    Args:
        warning: one dict from `station_warnings`.
        now_ms: the current epoch ms, for "… ago".
        since_text: the stale warning's time, already formatted in the
            station's timezone (the caller has the formatter); ignored for
            other kinds.

    Returns:
        e.g. "No new readings from the station since Jan 1, 2:05 PM (2 hr,
        10 min ago)."
    """
    kind = warning.get("kind")
    if kind == "stale":
        ago = _ago_text(max(0, now_ms - warning["since_ms"]))
        return i18n.tf("No new readings from the station since {0} ({1} ago).", since_text, ago)
    if kind == "offline":
        return i18n.t("SenseCAP reports the station as offline.")
    percent = warning.get("percent")
    return (i18n.tf("The station's battery is low ({0}%).", percent) if percent is not None
            else i18n.t("The station's battery is low."))
