#!/usr/bin/env python3
"""Windy Stations API v2 observation-upload client.

Builds and sends ``GET /api/v2/observation/update``
(https://stations.windy.com/api-reference) and interprets Windy's response:

* The station is named by the ``id`` query parameter, the observation time
  by ``ts`` (POSIX seconds — the reading's own time, not "now"; Windy
  rejects observations more than 2 hours old), and the measurements by
  ``unit_conversion.convert_readings_to_windy_fields``'s metric fields.
* The station password goes in an ``Authorization: Bearer`` header rather
  than the ``PASSWORD`` query parameter Windy also accepts, so it never
  appears in a URL — ``http_client`` logs every URL (masking ``PASSWORD``
  anyway, but a header keeps it out entirely).
* Windy's documented responses: 200 accepted; 400 bad station password or
  a payload that failed validation; 401 no password sent; 409 duplicate
  (the same payload sent again — the data is already there, so this counts
  as published); 429 rate limit exceeded, with a JSON ``retry_after`` ISO
  timestamp for when uploads are allowed again (Windy accepts at most one
  upload every 5 minutes — see ``publisher.py``'s ``RateLimit``).

Sending goes through ``http_client.logged_request``, the same shared
helper every other daemon uses; it logs a non-2xx status (including 409)
as a FAILURE at the transport level, and this module interprets the status
on top of that, the same split the Weather Underground publisher's
``wunderground_client.py`` uses.
"""
import datetime
import json
import urllib.parse
import urllib.request

import http_client


class WindyPublishError(Exception):
    """Raised when a reading could not be published to Windy.

    Covers: no convertible fields to send, a transport-level failure, or an
    HTTP status other than 200/409. Callers catch this one type to log the
    failure and retry the same reading on a later check.
    """


class WindyRateLimited(WindyPublishError):
    """Raised for HTTP 429: Windy wants no uploads until ``retry_after``.

    Attributes:
        retry_after (float | None): Epoch seconds when uploads are allowed
            again, from the response's ``retry_after`` field, or ``None``
            if the response didn't carry a parseable one.
    """

    def __init__(self, message, retry_after):
        super().__init__(message)
        self.retry_after = retry_after


#: Software name sent as ``softwaretype``, shown on the station's Windy page.
SOFTWARE_TYPE = "SenseCAP-Windy-Publisher"


def build_request(config, timestamp_ms, windy_fields):
    """Builds the outbound observation-upload request.

    Args:
        config (dict): As returned by ``config.load_config()`` — needs
            ``host``, ``station_id``, ``station_password``.
        timestamp_ms (int): The reading's observation time, epoch ms.
        windy_fields (dict[str, float]): As returned by
            ``unit_conversion.convert_readings_to_windy_fields``.

    Returns:
        urllib.request.Request: A ``GET`` with ``id``, ``ts`` (whole
        seconds), ``softwaretype`` and the fields in the query string, and
        the password in an ``Authorization: Bearer`` header.
    """
    query = {
        "id": config["station_id"],
        "ts": int(timestamp_ms // 1000),
        "softwaretype": SOFTWARE_TYPE,
    }
    query.update(windy_fields)
    url = f"{config['host']}?{urllib.parse.urlencode(query)}"
    return urllib.request.Request(
        url, method="GET", headers={"Authorization": f"Bearer {config['station_password']}"}
    )


def parse_retry_after(body):
    """Reads the ``retry_after`` time out of a 429 response body.

    Args:
        body (bytes): The response body, e.g.
            ``{"retry_after": "2024-03-30T12:40:00.000Z"}``.

    Returns:
        float | None: That time as epoch seconds, or ``None`` if the body
        isn't JSON or has no parseable ``retry_after`` (a timestamp with no
        zone is taken as UTC).
    """
    try:
        value = json.loads(body.decode("utf-8"))["retry_after"]
        moment = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, AttributeError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    return moment.timestamp()


def publish(config, logger, status_tracker, timestamp_ms, windy_fields):
    """Publishes one reading to Windy.

    Args:
        config (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Passed through to
            ``http_client.logged_request``.
        status_tracker (daemon_status.StatusTracker): Passed through to
            ``http_client.logged_request``.
        timestamp_ms (int): The reading's observation time.
        windy_fields (dict[str, float]): The fields to upload.

    Returns:
        str: A short outcome for logging — Windy's response body for a 200,
        or ``"duplicate (already received)"`` for a 409.

    Raises:
        WindyRateLimited: On HTTP 429.
        WindyPublishError: If `windy_fields` is empty, the request failed
            outright, or Windy returned any other non-200 status.
    """
    if not windy_fields:
        raise WindyPublishError(
            "No SenseCAP measurement in this reading maps to a Windy field "
            "(see unit_conversion.MEASUREMENT_TO_WINDY_FIELD) — nothing to publish"
        )

    request = build_request(config, timestamp_ms, windy_fields)
    try:
        status, body = http_client.logged_request(
            request,
            description="observation/update (Windy upload)",
            logger=logger,
            status_tracker=status_tracker,
        )
    except http_client.RequestFailed as exc:
        raise WindyPublishError(str(exc)) from exc

    text = body.decode("utf-8", errors="replace").strip()
    if status == 200:
        return text
    if status == 409:
        return "duplicate (already received)"
    if status == 429:
        raise WindyRateLimited(f"Windy rate limit exceeded: {text[:200]!r}", parse_retry_after(body))
    if status == 400:
        raise WindyPublishError(
            f"Windy rejected the station password or the payload (HTTP 400): {text[:200]!r}"
        )
    if status == 401:
        raise WindyPublishError("Windy says no station password was sent (HTTP 401)")
    raise WindyPublishError(f"Windy returned HTTP {status}: {text[:200]!r}")
