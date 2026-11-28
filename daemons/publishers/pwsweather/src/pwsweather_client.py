#!/usr/bin/env python3
"""PWSWeather upload client.

PWSWeather (https://www.pwsweather.com) accepts the same query-string
upload as Weather Underground's PWS Upload Protocol
(https://support.weather.com/s/article/PWS-Upload-Protocol?language=en_US)
— same ``ID``/``PASSWORD``/``dateutc``/``action=updateraw`` parameters,
same field names and units (``tempf``, ``baromin``, ``dailyrainin``, ...)
— just sent to PWSWeather's own endpoint (``config.DEFAULT_HOST``), with
the station's PWSWeather API key as ``PASSWORD``. That's why this daemon's
``unit_conversion.py`` is the Weather Underground publisher's, unchanged.
The endpoint and the response rules below follow WeeWX's own PWSWeather
uploader (``weewx/restx.py``'s ``StdPWSWeather``/``AmbientThread``), the
most widely deployed client of this API, since PWSWeather publishes no
formal specification of its own. Builds and sends that ``GET`` request
("Rapid Fire" is not used — a plain ``action=updateraw`` upload, matching
the poller's own update cadence) and interprets PWSWeather's response.

Sending itself goes through ``http_client.logged_request`` (see
``daemons/include/src/http_client.py``), the same shared helper
``daemons/poller/src/sensecap_client.py`` uses — it already logs the
request/response and updates ``status_tracker`` purely at the *transport*
level (was an HTTP response received, and was its status 2xx).
PWSWeather layers a second, HTTP-status-independent notion of failure on
top of that: a completed request that PWSWeather rejects still comes back
as HTTP 200, with a body line starting ``ERROR`` (bad station ID/API key)
or containing ``invalid`` (a garbled/rejected field). Unlike Weather
Underground, it sends no positive ``"success"`` confirmation, so any other
200 body counts as accepted (WeeWX's rule too). This module checks
for that on top of ``http_client``'s transport-level check, but
deliberately does *not* call ``status_tracker.record_request_result`` a
second time for it — the same choice ``sensecap_client.fetch_latest_telemetry``
makes for its own application-level failures (a 200 response with an
unparseable/incomplete body): the HTTP layer's outcome is what gets
counted/timestamped, and the richer failure is surfaced to the caller via
an exception for logging and retry-scheduling purposes instead.
"""
import datetime
import urllib.parse
import urllib.request

import http_client


class PWSPublishError(Exception):
    """Raised when a reading could not be published to PWSWeather.

    Covers every way a publish attempt can fail to result in a confirmed
    upload: no convertible fields to send, a transport-level failure, a
    non-2xx HTTP status, or an HTTP 200 whose body reports a rejection.
    Callers only need to catch this one type to decide how to log the
    failure and that a retry on the next check is warranted.
    """


def _format_dateutc(timestamp_ms):
    """Formats a reading timestamp as PWS's required ``dateutc`` value.

    Args:
        timestamp_ms (int): Epoch milliseconds — the same
            ``timestamp_ms`` the SenseCAP Poller wrote to
            ``/var/tmp/SenseCAP.data``, i.e. the reading's own observation
            time, not "now". Publishing with the reading's real timestamp
            (rather than ``dateutc=now``) keeps PWSWeather's
            record of *when* this observation happened accurate even if
            this daemon's check-and-publish cycle runs somewhat later.

    Returns:
        str: ``"YYYY-MM-DD HH:MM:SS"`` in UTC, the exact format the PWS
        Upload Protocol expects for ``dateutc`` (space and colons are
        percent-encoded automatically by ``urllib.parse.urlencode`` when
        this is placed in the query string).
    """
    dt = datetime.datetime.fromtimestamp(timestamp_ms / 1000, tz=datetime.timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def build_request(config, timestamp_ms, pws_fields):
    """Builds the outbound PWS Upload Protocol request.

    Args:
        config (dict): As returned by ``config.load_config()`` — needs
            ``host``, ``station_id``, ``station_key``.
        timestamp_ms (int): The reading's observation time; see
            :func:`_format_dateutc`.
        pws_fields (dict[str, float]): As returned by
            ``unit_conversion.convert_readings_to_pws_fields`` — merged
            into the query string alongside the protocol's required
            fields.

    Returns:
        urllib.request.Request: A ``GET`` request, ready to hand to
        ``http_client.logged_request``. The PWS Upload Protocol
        authenticates via the ``ID``/``PASSWORD`` query parameters
        themselves (no HTTP auth header), unlike SenseCAP's Basic-auth
        scheme in ``sensecap_client.py``.
    """
    query = {
        "ID": config["station_id"],
        "PASSWORD": config["station_key"],
        "dateutc": _format_dateutc(timestamp_ms),
        "action": "updateraw",
        "softwaretype": "SenseCAP-PWSWeather-Publisher",
    }
    query.update(pws_fields)
    url = f"{config['host']}?{urllib.parse.urlencode(query)}"
    return urllib.request.Request(url, method="GET")


def response_rejection(text):
    """Checks a PWSWeather HTTP 200 response body for a rejection.

    Args:
        text (str): The decoded response body.

    Returns:
        str | None: A description of the rejection for logging — a line
        starting ``ERROR`` means a bad station ID/API key, a line
        containing ``invalid`` (case-sensitive, as WeeWX matches it) means
        a rejected upload — or ``None`` if the body has neither and the
        upload was accepted.
    """
    for line in text.splitlines():
        if line.startswith("ERROR"):
            return f"PWSWeather rejected the station ID/API key: {line[:200]!r}"
        if "invalid" in line:
            return f"PWSWeather rejected the upload: {line[:200]!r}"
    return None


def publish(config, logger, status_tracker, timestamp_ms, pws_fields):
    """Publishes one reading to PWSWeather.

    Args:
        config (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Passed through to
            ``http_client.logged_request``.
        status_tracker (daemon_status.StatusTracker): Passed through to
            ``http_client.logged_request``; see the module docstring for
            why this module itself never calls it a second time.
        timestamp_ms (int): The reading's observation time.
        pws_fields (dict[str, float]): As returned by
            ``unit_conversion.convert_readings_to_pws_fields``.

    Returns:
        str: PWSWeather's response body (possibly empty — it sends no
        fixed confirmation text), for logging.

    Raises:
        PWSPublishError: If `pws_fields` is empty (nothing convertible to
            send), the request failed outright, returned a non-2xx
            status, or returned a 200 whose body reports a rejection (see
            :func:`response_rejection`).
    """
    if not pws_fields:
        raise PWSPublishError(
            "No SenseCAP measurement in this reading converts to a PWS field "
            "(see unit_conversion.MEASUREMENT_TO_PWS_FIELD) — nothing to publish"
        )

    request = build_request(config, timestamp_ms, pws_fields)
    try:
        status, body = http_client.logged_request(
            request,
            description="pwsupdate (PWSWeather upload)",
            logger=logger,
            status_tracker=status_tracker,
        )
    except http_client.RequestFailed as exc:
        raise PWSPublishError(str(exc)) from exc

    if status != 200:
        raise PWSPublishError(f"PWSWeather returned HTTP {status}: {body[:200]!r}")

    text = body.decode("utf-8", errors="replace").strip()
    rejection = response_rejection(text)
    if rejection is not None:
        raise PWSPublishError(rejection)

    return text
