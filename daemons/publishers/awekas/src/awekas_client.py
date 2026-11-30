#!/usr/bin/env python3
"""AWEKAS upload client.

AWEKAS's upload is one ``GET <host>?val=<fields>`` (default host
``http://data.awekas.at/eingabe_pruefung.php``), with the reading packed
into a 25-field, semicolon-separated ``val`` string. The layout below
follows weewx's AWEKAS uploader (``weewx/restx.py``, ``AWEKASThread``),
the reference implementation most station software copies:

    1 username            2 MD5 hex of the password
    3 date dd.mm.yyyy UTC 4 time HH:MM UTC
    5 temp °C             6 humidity %
    7 pressure hPa        8 rain since midnight, mm
    9 wind km/h           10 wind direction °
    11-13 (blank: weather condition, warning text, snow height)
    14 language           15 (blank: tendency)
    16 gust km/h          17 (blank: solar radiation W/m²)
    18 UV index           19 brightness, lux
    20 (blank: sunshine hours)  21 soil temperature °C
    22 rain rate mm/h     23 software name
    24 longitude          25 latitude

Missing values are sent as empty fields. AWEKAS answers ``200`` with a
body whose first non-blank line starts ``OK`` on success, or
``Benutzer/Passwort Fehler`` ("user/password error") for bad
credentials; anything else is a failure.

The password hash is the credential here, and it's a field inside
``val`` that ``http_client.redact_url`` can't see, so :func:`logged_url`
masks it and that is passed to ``http_client.logged_request``.
"""
import hashlib
import time
import urllib.parse
import urllib.request

import http_client


class AwekasPublishError(Exception):
    """Raised when a reading could not be published to AWEKAS.

    Covers no values to send, a transport failure, an HTTP error status,
    bad credentials, or any other response. Callers log it and retry the
    same reading on a later check.
    """


#: Software name sent in field 23.
SOFTWARE_NAME = "SenseCAP-AWEKAS-Publisher_1.0"

#: Mask shown in place of the password hash in logged URLs.
_REDACTION = "*" * 8

#: Characters left unescaped in ``val``: the field separator and the
#: punctuation in dates, times and decimals, so the string arrives exactly
#: as AWEKAS expects; anything else (e.g. a space in a username) is
#: percent-encoded.
_VAL_SAFE = ";.:-_"


def password_hash(password):
    """The unsalted MD5 hex digest AWEKAS takes in place of the password.

    Args:
        password (str): The AWEKAS data-account password.

    Returns:
        str: 32 lowercase hex characters.
    """
    return hashlib.md5(password.encode("utf-8")).hexdigest()


def build_val(config, timestamp_ms, values, hash_text):
    """Builds the 25-field ``val`` string.

    Args:
        config (dict): Needs ``username``, ``language``, ``latitude``,
            ``longitude``.
        timestamp_ms (int): The reading's time, epoch ms (sent as UTC).
        values (dict[str, str]): From
            ``unit_conversion.convert_readings_to_awekas_values``.
        hash_text (str): The password hash, or a mask for logging.

    Returns:
        str: The semicolon-joined fields, unescaped.
    """
    moment = time.gmtime(timestamp_ms / 1000)
    fields = [
        config["username"],
        hash_text,
        time.strftime("%d.%m.%Y", moment),
        time.strftime("%H:%M", moment),
        values.get("temp", ""),
        values.get("humidity", ""),
        values.get("pressure", ""),
        values.get("dailyrain", ""),
        values.get("wind", ""),
        values.get("winddir", ""),
        "", "", "",
        config["language"],
        "",
        values.get("gust", ""),
        "",
        values.get("uv", ""),
        values.get("brightness", ""),
        "",
        values.get("soiltemp", ""),
        values.get("rainrate", ""),
        SOFTWARE_NAME,
        str(config["longitude"]),
        str(config["latitude"]),
    ]
    return ";".join(fields)


def _url(config, val):
    """The upload URL for a ``val`` string.

    Args:
        config (dict): Needs ``host``.
        val (str): From :func:`build_val`.

    Returns:
        str: ``<host>?val=<val, percent-encoded except _VAL_SAFE>``.
    """
    return f"{config['host']}?val={urllib.parse.quote(val, safe=_VAL_SAFE)}"


def build_request(config, timestamp_ms, values):
    """Builds the outbound upload request.

    Args:
        config (dict): As returned by ``config.load_config()``.
        timestamp_ms (int): The reading's time, epoch ms.
        values (dict[str, str]): The measurement values.

    Returns:
        urllib.request.Request: The ``GET``, carrying the real hash.
    """
    val = build_val(config, timestamp_ms, values, password_hash(config["password"]))
    return urllib.request.Request(_url(config, val), method="GET")


def logged_url(config, timestamp_ms, values):
    """The same URL as :func:`build_request`'s, with the hash masked, for the log.

    Args:
        config (dict): As returned by ``config.load_config()``.
        timestamp_ms (int): The reading's time, epoch ms.
        values (dict[str, str]): The measurement values.

    Returns:
        str: The upload URL with field 2 replaced by ``********``.
    """
    return _url(config, build_val(config, timestamp_ms, values, _REDACTION))


def publish(config, logger, status_tracker, timestamp_ms, values):
    """Publishes one reading to AWEKAS.

    Args:
        config (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Passed to ``http_client``.
        status_tracker (daemon_status.StatusTracker): Passed to ``http_client``.
        timestamp_ms (int): The reading's time, epoch ms.
        values (dict[str, str]): The measurement values.

    Returns:
        str: AWEKAS's ``OK`` line, for the log.

    Raises:
        AwekasPublishError: If `values` is empty, the request failed, or
            AWEKAS answered with an error status or anything but ``OK``.
    """
    if not values:
        raise AwekasPublishError("No SenseCAP measurement in this reading maps to an AWEKAS field")
    try:
        status, body = http_client.logged_request(
            build_request(config, timestamp_ms, values),
            description="eingabe_pruefung (AWEKAS upload)",
            logger=logger,
            status_tracker=status_tracker,
            logged_url=logged_url(config, timestamp_ms, values),
        )
    except http_client.RequestFailed as exc:
        raise AwekasPublishError(str(exc)) from exc

    text = body.decode("utf-8", errors="replace")
    if not 200 <= status < 300:
        raise AwekasPublishError(f"AWEKAS returned HTTP {status}: {text.strip()[:200]!r}")
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("OK"):
            return line
        if line.startswith("Benutzer/Passwort Fehler"):
            raise AwekasPublishError("AWEKAS rejected the username or password (Benutzer/Passwort Fehler)")
        raise AwekasPublishError(f"AWEKAS answered {line[:200]!r}")
    raise AwekasPublishError("AWEKAS returned an empty response")
