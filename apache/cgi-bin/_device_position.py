#!/usr/bin/env python3
"""SenseCAP Device Management API — view_devices (POST), used to look up
the weather station's own registered position and display name.

This is the single source of truth for "where is the station" across
current_weather.py's forecast and Air Quality tile — previously a separate
config.ini [location] section that had to be kept in sync by hand (and, in
practice, didn't agree with what was actually set in the SenseCAP Portal).
The device's name (shown in the page title) comes from the same API call —
position and name are both fields on the same view_devices record, so
get_device_position() and get_device_name() share one fetch+cache via
_get_device_record() rather than each hitting SenseCAP separately.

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
import _i18n as i18n

# Cache key namespace for this module's view_devices lookups, passed to
# `_cache.read`/`_cache.write` as the `endpoint` argument. Keeps this
# module's cache entries from colliding with the Device Data API endpoints'
# cache entries in _common.py, which use the SenseCAP endpoint name itself.
CACHE_ENDPOINT = "sensecap_device_position"
# Device position is manually-entered, static metadata (position_source: 0
# for hardware with no onboard GPS) — it essentially never changes, so this
# caches aggressively. Unlike the telemetry/AQI caches, there's no "the
# data's own timestamp" to key freshness off of (it isn't a reading), so
# this falls back to fetch time, which is the sensible choice for data that
# is static rather than time-series. Expressed in milliseconds: 24 hours.
CACHE_MS = 24 * 60 * 60 * 1000


def get_device_position(device_eui, config):
    """Look up a device's registered latitude/longitude on SenseCAP.

    Args:
        device_eui: the SenseCAP device EUI identifying the station.
        config: dict of settings loaded from config.ini (host/api_id/api_key
            needed to authenticate the SenseCAP request if not already
            cached).

    Returns:
        A `(latitude, longitude)` tuple.

    Raises:
        ApiError: if SenseCAP has no position on file for this device
            (status 502), or the underlying request/lookup fails (see
            `_get_device_record`).
    """
    record = _get_device_record(device_eui, config)

    position = record.get("position") or {}
    latitude, longitude = position.get("latitude"), position.get("longitude")
    if latitude is None or longitude is None:
        raise ApiError(
            502, i18n.tf("SenseCAP has no position on file for {0} — set one in the SenseCAP Portal", device_eui)
        )

    return latitude, longitude


def get_device_name(device_eui, config):
    """Look up a device's display name on SenseCAP, if it has one.

    Args:
        device_eui: the SenseCAP device EUI identifying the station.
        config: dict of settings loaded from config.ini (host/api_id/api_key
            needed to authenticate the SenseCAP request if not already
            cached).

    Returns:
        The device's display name from SenseCAP, or None if it has none
        set. Unlike get_device_position, an unset name isn't an error —
        callers just fall back to not showing one (e.g. the page title's
        " - <name>" suffix is simply omitted).

    Raises:
        ApiError: if the underlying request/lookup fails (see
            `_get_device_record`); a merely-unset name is not an error.
    """
    record = _get_device_record(device_eui, config)
    return record.get("device_name") or None


def _get_device_record(device_eui, config):
    """Fetch (or reuse a cached copy of) one device's full view_devices record.

    Args:
        device_eui: the SenseCAP device EUI identifying the station.
        config: dict of settings loaded from config.ini, forwarded to
            `_fetch_raw` when a live request is needed.

    Returns:
        The raw devices[0] dict from view_devices (position, name,
        and whatever else SenseCAP includes), cached 24h. Shared by
        get_device_position and get_device_name — both are fields on the same
        record, so one fetch/cache entry serves both instead of each hitting
        SenseCAP separately.

    Raises:
        ApiError: if the SenseCAP request fails (non-200 status), the
            response body reports an application-level error (`code` !=
            "0"), or SenseCAP has no device record at all for this EUI.
    """
    query = {"device_eui": device_eui}

    cached = cache.read(CACHE_ENDPOINT, query)
    if cached is not None:
        _, body = cached
        data = json.loads(body)
        # A cached body is only ever written below, after it has already
        # passed both checks that follow — so re-validating it here is
        # belt-and-braces against a hand-edited/stale-format cache file
        # rather than something a well-behaved entry can trip.
        return _validate_device_record(data, device_eui)

    status, body = _fetch_raw(device_eui, config)
    if status != 200:
        raise ApiError(status, i18n.tf("SenseCAP returned HTTP {0}", status))
    data = json.loads(body)

    # Validated *before* the response is cached, not after. SenseCAP reports
    # application-level failures (rate limiting, a transient auth problem)
    # as an HTTP 200 whose body carries a non-"0" `code`, so caching first
    # pinned one of those error bodies in the cache for the full CACHE_MS
    # (24 hours) — every later request replayed it and re-raised the same
    # 502, leaving the Air Quality tile and the device name broken for a
    # day after SenseCAP itself had recovered.
    record = _validate_device_record(data, device_eui)
    cache.write(CACHE_ENDPOINT, query, status, body, round(time.time() * 1000), CACHE_MS)
    return record


def _validate_device_record(data, device_eui):
    """Check a view_devices response body and pull out its device record.

    Args:
        data: parsed JSON body of a view_devices response.
        device_eui: the SenseCAP device EUI that was requested; used only
            in the error message.

    Returns:
        The raw devices[0] dict from the response.

    Raises:
        ApiError: status 502 if the body reports an application-level
            error (`code` != "0"), or carries no device record at all.
    """
    if str(data.get("code")) != "0":
        raise ApiError(502, data.get("msg") or i18n.t("SenseCAP returned an error"))

    devices = data.get("data") or []
    if not devices:
        raise ApiError(502, i18n.tf("SenseCAP has no device record for {0}", device_eui))

    return devices[0]


def _fetch_raw(device_eui, config):
    """Perform the live HTTP POST to SenseCAP's view_devices endpoint.

    Args:
        device_eui: the SenseCAP device EUI to request the record for; sent
            as the sole entry of the `device_euis` JSON array SenseCAP
            expects.
        config: dict of settings loaded from config.ini; must contain
            `host` (SenseCAP API base URL), `api_id` and `api_key` (used to
            build the HTTP Basic Authorization header).

    Returns:
        A `(status, body_bytes)` tuple with the raw HTTP status code and
        response body, whether the request succeeded or SenseCAP returned
        an HTTP error status (both are returned normally, not raised, so
        the caller can inspect and report on the status itself).

    Raises:
        ApiError: with status 504 if the request times out, or 502 if the
            SenseCAP host can't be reached at all (DNS failure, connection
            refused, etc.).
    """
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
        # SenseCAP responded, but with a non-2xx status — return it as data
        # rather than raising, so the caller sees the same status/body it
        # would from a successful request.
        return exc.code, exc.read()
    except TimeoutError as exc:
        raise ApiError(504, i18n.t("Timed out waiting for the SenseCAP API")) from exc
    except urllib.error.URLError as exc:
        raise ApiError(502, i18n.tf("Could not reach the SenseCAP API: {0}", exc.reason)) from exc
