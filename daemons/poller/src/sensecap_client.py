#!/usr/bin/env python3
"""SenseCAP "latest telemetry" fetch logic for the Poller daemon.

Mirrors ``apache/cgi-bin/_common.py``'s ``fetch_sensecap``/
``_latest_reading_time_ms`` (same endpoint, same Basic-auth scheme, same
"find the newest point timestamp in the response" logic), reimplemented
here rather than imported: the Apache CGI code and this daemon are
different runtime targets (see ``daemons/poller/REQUIREMENTS.md`` point 2,
which points at the Apache code purely as a reference for *how* to talk to
the portal, not as something to share code with) that happen to speak the
same upstream API.

Per poller/REQUIREMENTS.md point 3, ``measurement_id`` is always omitted
from the request, so a single call returns every channel/measurement
SenseCAP has for the device.
"""
import base64
import datetime
import json
import urllib.parse
import urllib.request

import http_client


class TelemetryError(Exception):
    """Raised when a fetched response can't be used as telemetry data.

    Covers both "SenseCAP returned a non-2xx status" and "SenseCAP
    returned 200 but the body isn't the JSON shape we expect" — from the
    poll loop's point of view both mean "no usable data this cycle,
    schedule a retry", so they're collapsed into one exception type.
    """


def _build_request(device_eui, config):
    """Builds the outbound ``view_latest_telemetry_data`` request.

    Args:
        device_eui (str): Device to query.
        config (dict): As returned by ``config.load_config()`` — needs
            ``host``, ``api_id``, ``api_key``.

    Returns:
        urllib.request.Request: A GET request with Basic auth already
        attached, ready to hand to ``http_client.logged_request``.
    """
    query = urllib.parse.urlencode({"device_eui": device_eui})
    url = f"{config['host']}/view_latest_telemetry_data?{query}"

    request = urllib.request.Request(url)
    credentials = f"{config['api_id']}:{config['api_key']}".encode("utf-8")
    request.add_header(
        "Authorization", "Basic " + base64.b64encode(credentials).decode("ascii")
    )
    return request


def _parse_iso_to_epoch_ms(iso_time):
    """Converts a SenseCAP point timestamp (ISO-8601) to epoch milliseconds.

    Args:
        iso_time (str): e.g. ``"2026-08-17T12:30:00.000Z"``.

    Returns:
        int | None: Epoch milliseconds, or ``None`` if ``iso_time`` isn't
        a parseable timestamp (missing/malformed field in the response).
    """
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None
    return round(dt.timestamp() * 1000)


def latest_reading_time_ms(payload):
    """Finds the newest data-point timestamp across an entire response.

    A ``view_latest_telemetry_data`` response (with ``measurement_id``
    omitted) carries one "channel" per sensor measurement, each with its
    own latest point — this walks all of them and returns the single
    newest, which is what poller/REQUIREMENTS.md point 9 means by "the"
    timestamp used to schedule the next poll.

    Args:
        payload (dict): Parsed JSON body, shaped
            ``{"data": [{"points": [{"time": iso_string, ...}, ...]}, ...]}``.

    Returns:
        int | None: Epoch milliseconds of the newest point found, or
        ``None`` if the payload has no usable timestamps at all.
    """
    latest = None
    for channel in payload.get("data") or []:
        for point in channel.get("points") or []:
            ms = _parse_iso_to_epoch_ms(point.get("time"))
            if ms is not None and (latest is None or ms > latest):
                latest = ms
    return latest


def fetch_latest_telemetry(config, logger, status_tracker):
    """Fetches all-measurements latest telemetry for the configured device.

    Args:
        config (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Logger passed through
            to ``http_client.logged_request`` so the request and its
            outcome are logged per daemons/REQUIREMENTS.md point 7.
        status_tracker (daemon_status.StatusTracker): Updated with the
            request's outcome, same as above.

    Returns:
        tuple[dict, int]: ``(payload, timestamp_ms)`` — the parsed JSON
        response body, and the newest reading timestamp found in it (see
        :func:`latest_reading_time_ms`).

    Raises:
        TelemetryError: If the request failed outright, returned a
            non-2xx status, returned a body that isn't valid JSON, or
            returned JSON with no usable timestamp in it. In every case
            the underlying request has already been logged/tracked by
            ``http_client.logged_request`` (or, for a fully-failed
            request, by ``http_client.RequestFailed`` before it re-raises)
            — callers only need to catch this to decide how to schedule
            the next poll, not to ensure the attempt gets logged.
    """
    request = _build_request(config["device_eui"], config)
    try:
        status, body = http_client.logged_request(
            request,
            description="view_latest_telemetry_data",
            logger=logger,
            status_tracker=status_tracker,
        )
    except http_client.RequestFailed as exc:
        raise TelemetryError(str(exc)) from exc

    if status != 200:
        raise TelemetryError(f"SenseCAP returned HTTP {status}: {body[:500]!r}")

    try:
        payload = json.loads(body)
    except (ValueError, TypeError) as exc:
        raise TelemetryError(f"SenseCAP response was not valid JSON: {exc}") from exc

    timestamp_ms = latest_reading_time_ms(payload)
    if timestamp_ms is None:
        raise TelemetryError("SenseCAP response contained no usable data-point timestamp")

    return payload, timestamp_ms


class StationStatusError(Exception):
    """Raised when the station's running status couldn't be fetched or parsed.

    The status is an optional extra in the data file (see
    :func:`fetch_station_status`), so the poller catches this, logs a
    warning, and still writes the reading without it.
    """


def _build_status_request(device_eui, config):
    """Builds the outbound ``view_device_running_status`` request.

    Args:
        device_eui (str): Device to query.
        config (dict): As returned by ``config.load_config()`` — needs
            ``host``, ``api_id``, ``api_key``.

    Returns:
        urllib.request.Request: A JSON ``POST`` of ``{"device_euis":
        [device_eui]}`` with Basic auth attached — the same request
        ``apache/cgi-bin/_station_status.py`` sends.
    """
    body = json.dumps({"device_euis": [device_eui]}).encode("utf-8")
    request = urllib.request.Request(
        f"{config['host']}/view_device_running_status", data=body, method="POST"
    )
    request.add_header("Content-Type", "application/json")
    credentials = f"{config['api_id']}:{config['api_key']}".encode("utf-8")
    request.add_header(
        "Authorization", "Basic " + base64.b64encode(credentials).decode("ascii")
    )
    return request


def parse_station_status(payload):
    """Reduces a ``view_device_running_status`` response to the fields consumers use.

    Mirrors ``apache/cgi-bin/_station_status.py``'s ``parse_station_status``.

    Args:
        payload (dict): Parsed JSON body, shaped ``{"code": "0", "data":
            [{"online_status": 1, "battery_status": 1, "battery_digit":
            100, "report_frequency": 5, ...}]}`` — ``online_status`` 1 =
            online, ``battery_status`` 0 = low, ``report_frequency`` in
            minutes (0 or -1 when unknown).

    Returns:
        dict: ``{"online": bool, "battery_low": bool, "battery_percent":
        int | None, "report_interval_minutes": int | None}`` for the first
        device in the response.

    Raises:
        StationStatusError: On a non-``"0"`` code or an unexpected shape.
    """
    if not isinstance(payload, dict) or str(payload.get("code")) != "0":
        raise StationStatusError(f"SenseCAP status response was an error: {str(payload)[:200]}")
    devices = payload.get("data")
    if not isinstance(devices, list) or not devices or not isinstance(devices[0], dict):
        raise StationStatusError("SenseCAP returned no status for this device")
    device = devices[0]

    def as_int(name):
        """The device field `name` as an int, or None if absent/non-numeric."""
        value = device.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return int(value)

    frequency = as_int("report_frequency") or 0
    return {
        "online": as_int("online_status") != 0,
        "battery_low": as_int("battery_status") == 0,
        "battery_percent": as_int("battery_digit"),
        "report_interval_minutes": frequency if frequency > 0 else None,
    }


def fetch_station_status(config, logger, status_tracker):
    """Fetches the configured device's running status (online, battery).

    Written into the data file alongside each new reading (see
    ``poller.py``'s ``_write_data_file``) so a consumer such as the ntfy
    notifier daemon can warn about a low battery without its own SenseCAP
    credentials.

    Args:
        config (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Passed through to
            ``http_client.logged_request``.
        status_tracker (daemon_status.StatusTracker): Passed through to
            ``http_client.logged_request``.

    Returns:
        dict: As returned by :func:`parse_station_status`.

    Raises:
        StationStatusError: If the request failed, returned a non-200
            status or a body that isn't valid status JSON.
    """
    request = _build_status_request(config["device_eui"], config)
    try:
        status, body = http_client.logged_request(
            request,
            description="view_device_running_status",
            logger=logger,
            status_tracker=status_tracker,
        )
    except http_client.RequestFailed as exc:
        raise StationStatusError(str(exc)) from exc
    if status != 200:
        raise StationStatusError(f"SenseCAP returned HTTP {status}: {body[:200]!r}")
    try:
        payload = json.loads(body)
    except (ValueError, TypeError) as exc:
        raise StationStatusError(f"SenseCAP status response was not valid JSON: {exc}") from exc
    return parse_station_status(payload)
