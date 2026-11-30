#!/usr/bin/env python3
"""Weathercloud device-upload client.

Weathercloud publishes no API documentation (its FAQ says "we use our own
API for receiving data"). This follows the long-standing open-source
uploaders instead — pywws's ``pywws/service/weathercloud.py`` in
particular:

* ``GET <host>`` (default ``http://api.weathercloud.net/v01/set``) with
  the Weathercloud ID as ``wid``, the device key as ``key``, and the
  fields from ``unit_conversion.convert_readings_to_weathercloud_fields``
  (×10 metric) in the query string, plus ``ver`` and ``type``.
* Success is a response *body* of ``200``. The HTTP status itself is 200
  either way; an error comes back as a body of another HTTP-style code:
  ``400`` bad request, ``401`` wrong ID or key, ``429`` too frequent (the
  free plan accepts one upload per 10 minutes — see ``publisher.py``'s
  ``RateLimit``), ``500`` server error.
* No observation time is sent: Weathercloud dates each upload when it
  arrives, so ``publisher.py`` won't send a reading that's already old.

``http_client.redact_url`` masks ``key`` in every logged URL.
"""
import urllib.parse
import urllib.request

import http_client


class WeathercloudPublishError(Exception):
    """Raised when a reading could not be published to Weathercloud.

    Covers no fields to send, a transport failure, an HTTP error status,
    or a response body other than ``200``. Callers log it and retry the
    same reading on a later check.
    """


class WeathercloudRateLimited(WeathercloudPublishError):
    """Raised for a ``429`` body: the upload came too soon after the last one."""


#: Software version sent as ``ver``, shown on the device's Weathercloud page.
SOFTWARE_VERSION = "SenseCAP-Weathercloud-Publisher-1.0"

#: Device type code sent as ``type`` — the value pywws sends for a
#: generic third-party uploader.
DEVICE_TYPE = "481"

#: Weathercloud's error bodies, for the log.
_ERROR_BODIES = {
    "400": "bad request (a field failed validation)",
    "401": "wrong Weathercloud ID or key",
    "429": "uploads too frequent for this plan",
    "500": "Weathercloud server error",
}


def build_request(config, fields):
    """Builds the outbound upload request.

    Args:
        config (dict): As returned by ``config.load_config()`` — needs
            ``host``, ``weathercloud_id``, ``weathercloud_key``.
        fields (dict[str, int]): As returned by
            ``unit_conversion.convert_readings_to_weathercloud_fields``.

    Returns:
        urllib.request.Request: The ``GET``, ready to send.
    """
    query = {
        "wid": config["weathercloud_id"],
        "key": config["weathercloud_key"],
        "ver": SOFTWARE_VERSION,
        "type": DEVICE_TYPE,
    }
    query.update(fields)
    return urllib.request.Request(f"{config['host']}?{urllib.parse.urlencode(query)}", method="GET")


def publish(config, logger, status_tracker, fields):
    """Publishes one reading to Weathercloud.

    Args:
        config (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Passed to ``http_client``.
        status_tracker (daemon_status.StatusTracker): Passed to ``http_client``.
        fields (dict[str, int]): The fields to upload.

    Returns:
        str: ``"200"``, Weathercloud's success body, for the log.

    Raises:
        WeathercloudRateLimited: On a ``429`` body.
        WeathercloudPublishError: If `fields` is empty, the request failed,
            or Weathercloud answered with an error status or body.
    """
    if not fields:
        raise WeathercloudPublishError(
            "No SenseCAP measurement in this reading maps to a Weathercloud field — nothing to publish"
        )
    try:
        status, body = http_client.logged_request(
            build_request(config, fields),
            description="v01/set (Weathercloud upload)",
            logger=logger,
            status_tracker=status_tracker,
        )
    except http_client.RequestFailed as exc:
        raise WeathercloudPublishError(str(exc)) from exc

    text = body.decode("utf-8", errors="replace").strip()
    if status != 200:
        raise WeathercloudPublishError(f"Weathercloud returned HTTP {status}: {text[:200]!r}")
    if text == "200":
        return text
    meaning = _ERROR_BODIES.get(text, "unknown response")
    if text == "429":
        raise WeathercloudRateLimited(f"Weathercloud answered 429: {meaning}")
    raise WeathercloudPublishError(f"Weathercloud answered {text[:200]!r}: {meaning}")
