#!/usr/bin/env python3
"""OpenWeatherMap Weather Stations API 3.0 client.

Two calls, both JSON over HTTPS with the API key as the ``appid`` query
parameter (masked in every logged URL by ``http_client.redact_url``):

* ``POST <host>/stations`` registers a station (``external_id``, ``name``,
  ``latitude``, ``longitude``, ``altitude``) and answers HTTP 201 with the
  station's OpenWeatherMap ID. The docs' example spells that field ``ID``
  and their GET examples ``id``, so both are accepted. ``publisher.py``
  calls this once, when the config has no ``station_id``, and remembers
  the result.
* ``POST <host>/measurements`` sends a JSON *array* of measurement objects
  (``station_id``, ``dt`` in POSIX seconds, then the fields from
  ``unit_conversion.convert_readings_to_owm_fields``) and answers HTTP 204.

Errors: 400 input error, 401 invalid API key, 404 unknown station, 429
too many requests, 5xx server error. The body is
``{"code": <6 digits>, "message": "..."}``.
"""
import json
import urllib.parse
import urllib.request

import http_client


class OwmPublishError(Exception):
    """Raised when a measurement could not be sent, or a station registered.

    Callers log it and retry on a later check.
    """


def _url(config, path):
    """Builds an API URL with the key as ``appid``.

    Args:
        config (dict): Needs ``host`` and ``api_key``.
        path (str): ``"stations"`` or ``"measurements"``.

    Returns:
        str: ``<host>/<path>?appid=<key>``.
    """
    return f"{config['host']}/{path}?{urllib.parse.urlencode({'appid': config['api_key']})}"


def _json_request(url, payload):
    """A JSON ``POST`` request.

    Args:
        url (str): Target URL.
        payload (dict | list): Body, serialized as JSON.

    Returns:
        urllib.request.Request: The request, with ``Content-Type: application/json``.
    """
    return urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json"},
    )


def _error_text(status, body):
    """A short description of an error response, for the log.

    Args:
        status (int): HTTP status.
        body (bytes): Response body.

    Returns:
        str: e.g. ``"HTTP 401: Invalid API key"``.
    """
    text = body.decode("utf-8", errors="replace").strip()
    try:
        text = json.loads(text).get("message") or text
    except (ValueError, AttributeError):
        pass
    return f"HTTP {status}: {str(text)[:200]!r}"


def build_registration_request(config):
    """Builds the station-registration request.

    Args:
        config (dict): Needs ``host``, ``api_key``, ``external_id``,
            ``station_name``, ``latitude``, ``longitude``, ``altitude``.

    Returns:
        urllib.request.Request: The ``POST /stations``.
    """
    return _json_request(_url(config, "stations"), {
        "external_id": config["external_id"],
        "name": config["station_name"],
        "latitude": config["latitude"],
        "longitude": config["longitude"],
        "altitude": config["altitude"],
    })


def register_station(config, logger, status_tracker):
    """Registers this station with OpenWeatherMap.

    Args:
        config (dict): As for :func:`build_registration_request`.
        logger (daemon_logging.DailyRotatingLogger): Passed to ``http_client``.
        status_tracker (daemon_status.StatusTracker): Passed to ``http_client``.

    Returns:
        str: The new station's OpenWeatherMap ID.

    Raises:
        OwmPublishError: If the request failed, didn't answer 200/201, or
            the answer carries no ID.
    """
    try:
        status, body = http_client.logged_request(
            build_registration_request(config), description="stations (OpenWeatherMap register)",
            logger=logger, status_tracker=status_tracker,
        )
    except http_client.RequestFailed as exc:
        raise OwmPublishError(str(exc)) from exc
    if status not in (200, 201):
        raise OwmPublishError(f"Station registration failed: {_error_text(status, body)}")
    try:
        answer = json.loads(body.decode("utf-8"))
        station_id = answer.get("ID") or answer.get("id")
    except (ValueError, UnicodeDecodeError, AttributeError) as exc:
        raise OwmPublishError(f"Station registration answer was not JSON: {body[:200]!r}") from exc
    if not station_id:
        raise OwmPublishError(f"Station registration answer has no station ID: {body[:200]!r}")
    return str(station_id)


def build_measurement_request(config, station_id, timestamp_ms, fields):
    """Builds the measurement-upload request.

    Args:
        config (dict): Needs ``host`` and ``api_key``.
        station_id (str): The station's OpenWeatherMap ID.
        timestamp_ms (int): The reading's time, epoch ms.
        fields (dict[str, float]): From ``unit_conversion``.

    Returns:
        urllib.request.Request: ``POST /measurements`` with a one-element array.
    """
    measurement = {"station_id": station_id, "dt": int(timestamp_ms // 1000)}
    measurement.update(fields)
    return _json_request(_url(config, "measurements"), [measurement])


def publish(config, logger, status_tracker, station_id, timestamp_ms, fields):
    """Sends one reading to OpenWeatherMap.

    Args:
        config (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Passed to ``http_client``.
        status_tracker (daemon_status.StatusTracker): Passed to ``http_client``.
        station_id (str): The station's OpenWeatherMap ID.
        timestamp_ms (int): The reading's time, epoch ms.
        fields (dict[str, float]): The fields to send.

    Returns:
        str: ``"HTTP 204"`` (or the 2xx status received), for the log.

    Raises:
        OwmPublishError: If `fields` is empty, the request failed, or the
            answer wasn't a 2xx status.
    """
    if not fields:
        raise OwmPublishError("No SenseCAP measurement in this reading maps to an OpenWeatherMap field")
    try:
        status, body = http_client.logged_request(
            build_measurement_request(config, station_id, timestamp_ms, fields),
            description="measurements (OpenWeatherMap upload)",
            logger=logger, status_tracker=status_tracker,
        )
    except http_client.RequestFailed as exc:
        raise OwmPublishError(str(exc)) from exc
    if not 200 <= status < 300:
        raise OwmPublishError(_error_text(status, body))
    return f"HTTP {status}"
