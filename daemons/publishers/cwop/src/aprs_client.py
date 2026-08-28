#!/usr/bin/env python3
"""CWOP APRS-IS client.

The Citizen Weather Observer Program doesn't have an HTTP upload endpoint
the way Weather Underground's PWS Upload Protocol does — reports are
relayed over **APRS-IS** (the APRS-over-TCP/IP network CWOP piggybacks
on), a small line-oriented text protocol over a plain TCP socket:

    1. Connect to an APRS-IS server (``host``/``port`` from config,
       default ``cwop.aprs.net:14580`` — CWOP's own recommended ingest
       point, which round-robins across nearby CWOP-affiliated servers).
    2. Read the server's one-line banner (informational only).
    3. Send a login line identifying the station
       (:func:`_build_login_line`).
    4. Read the server's one-line login response (``# logresp CALLSIGN
       verified/unverified, server ...``).
    5. Send the weather report line itself (:func:`build_weather_packet`),
       built from the fields :mod:`unit_conversion` produced.
    6. Close the connection — APRS-IS is fire-and-forget for a client that
       is only *sending* (not relaying/receiving) traffic; there is no
       per-packet delivery acknowledgment the way Weather Underground's
       ``"success"`` response body gives.

Because of that last point, this module's notion of "the publish
succeeded" is necessarily weaker than
``wunderground_client.publish``'s: it means the TCP connection, login, and
packet send all completed without a transport-level error, **not** that
CWOP's downstream analysis confirmed receipt of a well-formed report. A
bad ``passcode`` still connects and sends fine — the server just marks the
login "unverified" in its response line, which is logged as a WARNING
here (see :func:`publish`) so it's visible in the daemon's own log without
being treated as a publish failure (CWOP explicitly supports unverified,
non-ham station IDs — see cwop/README.md's "Station ID and passcode").

Unlike ``http_client.logged_request`` (used by the poller and the WU
publisher), this module can't reuse that helper — it's built around
``urllib.request.Request``, which has no meaning for a raw APRS-IS socket
— so it implements its own send-and-log-and-track logic directly here,
following the same SUCCESS/FAILURE/ERROR logging vocabulary and
``status_tracker.record_request_result`` bookkeeping ``http_client`` uses,
so this daemon's status reports (`daemons/include/src/daemon_status.py`)
read the same way every other daemon's does even though the transport
underneath is different.
"""
import datetime
import socket

#: Identifies this software to the APRS-IS server in the login line (the
#: ``vers`` field) and as a trailing comment on the weather packet itself
#: — conventional practice for APRS software, and useful for CWOP's own
#: operators if they ever need to trace a misbehaving uploader back to the
#: software that sent it.
SOFTWARE_NAME = "SenseCAP-CWOP-Publisher"
SOFTWARE_VERSION = "1.0"

#: Socket timeout, in seconds, for connecting and for each read/write.
#: Generous relative to a local network call since APRS-IS servers are
#: sometimes slow to respond to a fresh login, but still well under this
#: daemon's minimum check_interval_seconds (see config.py) so one slow
#: attempt can't stack up behind the next scheduled check.
_SOCKET_TIMEOUT_SECONDS = 15

#: Bounds enforced when formatting each fixed-width APRS field — values
#: outside these ranges are clamped rather than rejected, since a clamped-
#: but-published report is more useful than no report at all for a
#: transient sensor glitch (an out-of-range gust reading, say).
_TEMP_MIN, _TEMP_MAX = -99, 999
_HUMIDITY_MIN, _HUMIDITY_MAX = 1, 100


class CWOPPublishError(Exception):
    """Raised when a reading could not be sent to the CWOP APRS-IS network.

    Covers every way a publish attempt can fail before the packet is on
    the wire: no convertible fields to send, or a transport-level failure
    (DNS, connection refused, timeout). It deliberately does *not* cover
    an "unverified" login (see the module docstring) — that's a
    successfully-sent report, just one CWOP may not fully trust the
    identity of, so it's logged as a warning rather than raised. Callers
    only need to catch this one type to decide how to log the failure and
    that a retry on the next check is warranted.
    """


def _format_latitude(latitude):
    """Formats a signed decimal latitude as APRS's ``DDMM.mmN``/``DDMM.mmS``.

    Args:
        latitude (float): Decimal degrees, -90 to 90 (already validated by
            ``config.load_config``).

    Returns:
        str: Exactly 8 characters, e.g. ``4903.50N`` for 49.0583...°N.
    """
    hemisphere = "N" if latitude >= 0 else "S"
    # Round to whole hundredths of a minute *first*, then split into
    # degrees/minutes — splitting first and rounding the minutes
    # afterwards lets a value just under a whole degree (49.9999833, say)
    # round its minutes up to "60.00" and emit "4960.00N", which is not a
    # valid APRS coordinate (minutes must be < 60). divmod carries that
    # rounded-up minute into the degrees field instead.
    total_minutes = round(abs(latitude) * 60, 2)
    degrees, minutes = divmod(total_minutes, 60)
    return f"{int(degrees):02d}{minutes:05.2f}{hemisphere}"


def _format_longitude(longitude):
    """Formats a signed decimal longitude as APRS's ``DDDMM.mmE``/``DDDMM.mmW``.

    Args:
        longitude (float): Decimal degrees, -180 to 180 (already validated
            by ``config.load_config``).

    Returns:
        str: Exactly 9 characters, e.g. ``07201.75W`` for -72.029...°.
    """
    hemisphere = "E" if longitude >= 0 else "W"
    # Rounded to hundredths of a minute before the degrees/minutes split,
    # for the same "minutes must never format as 60.00" reason spelled out
    # in _format_latitude() above.
    total_minutes = round(abs(longitude) * 60, 2)
    degrees, minutes = divmod(total_minutes, 60)
    return f"{int(degrees):03d}{minutes:05.2f}{hemisphere}"


def _format_unsigned(value, width):
    """Formats a non-negative APRS field value as a zero-padded fixed-width string.

    Args:
        value (int): The value to format. Clamped to ``[0, 10**width - 1]``
            before formatting — see the module docstring's note on
            clamping.
        width (int): Field width in characters.

    Returns:
        str: `value`, clamped and zero-padded to exactly `width` digits.
    """
    clamped = max(0, min(int(round(value)), 10**width - 1))
    return f"{clamped:0{width}d}"


def _format_temperature(value):
    """Formats a signed Fahrenheit value as APRS's 3-character ``t`` field.

    Args:
        value (int): Whole degrees Fahrenheit, as produced by
            ``unit_conversion.celsius_to_fahrenheit_int``.

    Returns:
        str: Exactly 3 characters — zero-padded (e.g. ``077``) for
        non-negative values clamped to :data:`_TEMP_MAX`, or a leading
        ``-`` plus 2 digits (e.g. ``-05``) for negative values clamped to
        :data:`_TEMP_MIN`. APRS's own format has no room for a 3-digit
        negative number, so anything at or below -100°F is clamped to -99.
    """
    clamped = max(_TEMP_MIN, min(int(round(value)), _TEMP_MAX))
    if clamped < 0:
        return f"-{abs(clamped):02d}"
    return f"{clamped:03d}"


def _format_humidity(value):
    """Formats a humidity percentage as APRS's 2-character ``h`` field.

    Args:
        value (int): Whole-percent relative humidity, as produced by
            ``unit_conversion.humidity_int``.

    Returns:
        str: Exactly 2 characters. APRS represents 100% as ``00`` (there's
        no room for 3 digits) — every other value is clamped to
        :data:`_HUMIDITY_MIN`-99 and zero-padded normally.
    """
    clamped = max(_HUMIDITY_MIN, min(int(round(value)), _HUMIDITY_MAX))
    if clamped >= 100:
        return "00"
    return f"{clamped:02d}"


def _build_wx_segment(aprs_fields):
    """Builds the weather-data portion of an APRS weather report.

    Args:
        aprs_fields (dict[str, int]): As returned by
            ``unit_conversion.convert_readings_to_aprs_fields``.

    Returns:
        str: The field sequence APRS expects after the symbol code —
        wind direction/speed, then whichever of gust/temperature/rain-
        hourly/rain-last-24h/rain-since-midnight/humidity/pressure are
        present in `aprs_fields`, each in the fixed order and fixed width
        the APRS Weather Report format (chapter 12) requires:
        ``g``/``t``/``r``/``p``/``P``/``h``/``b``. Wind direction and
        speed are a single required *pair*: if either is missing, both are
        replaced with APRS's own ``.../...`` "unknown" placeholder rather
        than omitted outright, since a parser reading this line expects
        that token to be present in a fixed position. Every other field is
        genuinely optional and is simply left out of the line when this
        reading doesn't have it (mirrors ``wunderground_client``'s
        "publish whatever fields are present" approach).
    """
    wind_dir = aprs_fields.get("wind_dir_deg")
    wind_speed = aprs_fields.get("wind_speed_mph")
    if wind_dir is not None and wind_speed is not None:
        wind_part = f"{_format_unsigned(wind_dir, 3)}/{_format_unsigned(wind_speed, 3)}"
    else:
        wind_part = ".../..."

    parts = [wind_part]
    if "wind_gust_mph" in aprs_fields:
        parts.append(f"g{_format_unsigned(aprs_fields['wind_gust_mph'], 3)}")
    if "temp_f" in aprs_fields:
        parts.append(f"t{_format_temperature(aprs_fields['temp_f'])}")
    if "rain_1h_hundredths_in" in aprs_fields:
        parts.append(f"r{_format_unsigned(aprs_fields['rain_1h_hundredths_in'], 3)}")
    if "rain_last_24h_hundredths_in" in aprs_fields:
        parts.append(f"p{_format_unsigned(aprs_fields['rain_last_24h_hundredths_in'], 3)}")
    if "rain_since_midnight_hundredths_in" in aprs_fields:
        parts.append(f"P{_format_unsigned(aprs_fields['rain_since_midnight_hundredths_in'], 3)}")
    if "humidity_pct" in aprs_fields:
        parts.append(f"h{_format_humidity(aprs_fields['humidity_pct'])}")
    if "pressure_tenths_hpa" in aprs_fields:
        parts.append(f"b{_format_unsigned(aprs_fields['pressure_tenths_hpa'], 5)}")
    return "".join(parts)


def build_weather_packet(config, timestamp_ms, aprs_fields):
    """Builds the complete APRS weather report line for one reading.

    Args:
        config (dict): As returned by ``config.load_config()`` — needs
            ``station_id``, ``latitude``, ``longitude``.
        timestamp_ms (int): The reading's observation time, epoch
            milliseconds — the same ``timestamp_ms`` the SenseCAP Poller
            wrote to ``/var/tmp/SenseCAP.data``. Reported using the
            reading's own timestamp rather than "now", same reasoning as
            ``wunderground_client._format_dateutc``.
        aprs_fields (dict[str, int]): As returned by
            ``unit_conversion.convert_readings_to_aprs_fields``.

    Returns:
        str: A complete, unterminated APRS weather report line, e.g.
        ``CW1234>APRS,TCPIP*:@171200z4903.50N/07201.75W_202/005g010t077
        r000p000P000h50b10132.SenseCAP-CWOP-Publisher`` — ready to be sent
        with a ``\\r\\n`` terminator by :func:`publish`.
    """
    dt = datetime.datetime.fromtimestamp(timestamp_ms / 1000, tz=datetime.timezone.utc)
    day_hour_minute = dt.strftime("%d%H%M")
    latitude = _format_latitude(config["latitude"])
    longitude = _format_longitude(config["longitude"])
    wx_segment = _build_wx_segment(aprs_fields)
    return (
        f"{config['station_id']}>APRS,TCPIP*:"
        f"@{day_hour_minute}z{latitude}/{longitude}_{wx_segment}.{SOFTWARE_NAME}"
    )


def _build_login_line(config):
    """Builds the APRS-IS login line sent right after connecting.

    Args:
        config (dict): As returned by ``config.load_config()`` — needs
            ``station_id``, ``passcode``.

    Returns:
        str: e.g. ``user CW1234 pass -1 vers SenseCAP-CWOP-Publisher 1.0``
        — the standard APRS-IS login format
        (``user CALLSIGN pass PASSCODE vers SOFTWARE VERSION``).
        ``-1`` as the passcode is CWOP's documented convention for a
        non-ham-radio station ID (see cwop/README.md's "Station ID and
        passcode"); a real amateur-radio callsign uses the passcode
        computed by ``config.calc_passcode``.
    """
    return (
        f"user {config['station_id']} pass {config['passcode']} "
        f"vers {SOFTWARE_NAME} {SOFTWARE_VERSION}"
    )


def publish(config, logger, status_tracker, timestamp_ms, aprs_fields):
    """Sends one reading to CWOP over APRS-IS.

    Args:
        config (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Logger for this
            attempt.
        status_tracker (daemon_status.StatusTracker): Updated directly by
            this function — see the module docstring for why this can't
            go through ``http_client`` the way the WU publisher's
            equivalent call does.
        timestamp_ms (int): The reading's observation time.
        aprs_fields (dict[str, int]): As returned by
            ``unit_conversion.convert_readings_to_aprs_fields``.

    Returns:
        str: The server's one-line login response (e.g. ``# logresp
        CW1234 unverified, server FOURTH``), for logging by the caller.

    Raises:
        CWOPPublishError: If `aprs_fields` is empty (nothing convertible
            to send), or the connection/login/send sequence failed at the
            transport level (DNS failure, connection refused, timeout).
    """
    if not aprs_fields:
        raise CWOPPublishError(
            "No SenseCAP measurement in this reading converts to an APRS weather "
            "field (see unit_conversion.MEASUREMENT_TO_APRS_FIELD) — nothing to publish"
        )

    packet = build_weather_packet(config, timestamp_ms, aprs_fields)
    login_line = _build_login_line(config)
    host, port = config["host"], config["port"]
    description = f"CWOP APRS-IS upload to {host}:{port}"

    try:
        with socket.create_connection((host, port), timeout=_SOCKET_TIMEOUT_SECONDS) as sock:
            sock.settimeout(_SOCKET_TIMEOUT_SECONDS)
            with sock.makefile("rwb") as stream:
                banner = stream.readline()
                logger.info(f"{description}: server banner: {banner.decode('ascii', errors='replace').strip()!r}")

                stream.write(f"{login_line}\r\n".encode("ascii"))
                stream.flush()
                login_response = stream.readline()

                stream.write(f"{packet}\r\n".encode("ascii"))
                stream.flush()
    except (OSError, socket.timeout) as exc:
        reason = f"{description}: {exc}"
        logger.failure(reason)
        status_tracker.record_request_result(False, error_detail=reason)
        raise CWOPPublishError(reason) from exc

    login_text = login_response.decode("ascii", errors="replace").strip()
    logger.success(f"{description}: sent {packet!r} — login response: {login_text!r}")
    status_tracker.record_request_result(True)

    if "unverified" in login_text.lower():
        logger.warning(
            f"{description}: server reports station {config['station_id']!r} as "
            "unverified (check 'passcode' in cwop_publisher.ini) — the packet was "
            "still sent, but CWOP may discard reports from unverified stations that "
            "aren't registered CWOP IDs."
        )

    return login_text
