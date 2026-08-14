#!/usr/bin/env python3
"""SenseCAP Device Management API — view_devices (POST), used to look up
the weather station's own registered position.

This is the single source of truth for "where is the station" across
current_weather.py's forecast and Air Quality tile — previously a separate
config.ini [location] section that had to be kept in sync by hand (and, in
practice, didn't agree with what was actually set in the SenseCAP Portal).

Unlike the Device Data API endpoints in _common.py (GET, query-string
params), this is a POST with a JSON body, so it doesn't reuse
fetch_sensecap() directly — it builds its own request.
"""
import base64
import json
import time
import urllib.error
import urllib.request

import _cache as cache
from _common import ApiError

CACHE_ENDPOINT = "sensecap_device_position"
# Device position is manually-entered, static metadata (position_source: 0
# for hardware with no onboard GPS) — it essentially never changes, so this
# caches aggressively. Unlike the telemetry/AQI caches, there's no "the
# data's own timestamp" to key freshness off of (it isn't a reading), so
# this falls back to fetch time, which is the sensible choice for data that
# is static rather than time-series.
CACHE_MS = 24 * 60 * 60 * 1000


def get_device_position(device_eui, config):
    """Returns (latitude, longitude). Raises ApiError if SenseCAP has no
    position on file for this device, or the request fails."""
    query = {"device_eui": device_eui}

    cached = cache.read(CACHE_ENDPOINT, query)
    if cached is not None:
        _, body = cached
        data = json.loads(body)
    else:
        status, body = _fetch_raw(device_eui, config)
        if status != 200:
            raise ApiError(status, f"SenseCAP returned HTTP {status}")
        data = json.loads(body)
        cache.write(CACHE_ENDPOINT, query, status, body, round(time.time() * 1000), CACHE_MS)

    if str(data.get("code")) != "0":
        raise ApiError(502, data.get("msg") or "SenseCAP returned an error")

    devices = data.get("data") or []
    if not devices:
        raise ApiError(502, f"SenseCAP has no device record for {device_eui}")

    position = devices[0].get("position") or {}
    latitude, longitude = position.get("latitude"), position.get("longitude")
    if latitude is None or longitude is None:
        raise ApiError(
            502, f"SenseCAP has no position on file for {device_eui} — set one in the SenseCAP Portal"
        )

    return latitude, longitude


def _fetch_raw(device_eui, config):
    url = f"{config['host']}/view_devices"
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
        raise ApiError(504, "Timed out waiting for the SenseCAP API") from exc
    except urllib.error.URLError as exc:
        raise ApiError(502, f"Could not reach the SenseCAP API: {exc.reason}") from exc
