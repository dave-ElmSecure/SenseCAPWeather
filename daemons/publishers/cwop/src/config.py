#!/usr/bin/env python3
"""Configuration loading for the SenseCAP CWOP Publisher.

Mirrors the shape of
``daemons/publishers/weather_underground/src/config.py`` (same
``configparser``-based ``.ini`` file, same "raise a single ``ConfigError``
for any problem" approach, same ``check_interval_seconds``/minimum
reasoning), but carries CWOP/APRS-IS connection details instead of
Weather Underground PWS credentials — and, unlike Weather Underground, a
fixed station **position** (``latitude``/``longitude``): the PWS Upload
Protocol looks a station's location up server-side from its registered
station ID, but every APRS weather report carries its own position inline
(see ``aprs_client.build_weather_packet``), so this daemon needs it
locally. This daemon has no independent access to SenseCAP's own device-
position API the way the Apache/iOS/macOS platforms do (see the top-level
CLAUDE.md's "Station location" note) — per daemons/README.md, a publisher
only ever reads the poller's shared data file, it isn't a SenseCAP API
client itself — so ``latitude``/``longitude`` are plain config here,
matching what you'd enter when registering the same physical station on
CWOP's own site in the first place.

Config file location: by default, ``/etc/sensecap-weather/cwop_publisher.ini``
— the same shared ``/etc/sensecap-weather`` config root every daemon in
this repo uses (daemons/REQUIREMENTS.md's config/log directories are
host-wide, distinguished by file name, not per-daemon — see
``daemons/README.md``), just a different file within it. Override the path
with the ``SENSECAP_CWOP_PUBLISHER_CONFIG`` environment variable, same
purpose as the other daemons' equivalent variables.
"""
import configparser
import os

#: Default location of this daemon's config file once installed. See the
#: module docstring above for how it gets there and how to override it.
DEFAULT_CONFIG_PATH = "/etc/sensecap-weather/cwop_publisher.ini"

#: CWOP's own recommended APRS-IS ingest point when cwop_publisher.ini
#: doesn't override it — a round-robin DNS name that resolves to whichever
#: CWOP-affiliated APRS-IS server is nearest/least loaded, rather than one
#: fixed server. See cwop/README.md's "Publishing protocol" for
#: alternatives.
DEFAULT_HOST = "cwop.aprs.net"

#: APRS-IS's standard "full feed" TCP port, used for both receiving and
#: (as this daemon does) sending reports.
DEFAULT_PORT = 14580

#: How often, in seconds, to check ``/var/tmp/SenseCAP.data`` for a
#: reading newer than the last one published, when cwop_publisher.ini
#: doesn't override it. Same value and same reasoning as the WU
#: publisher's identical constant.
DEFAULT_CHECK_INTERVAL_SECONDS = 60

#: Floor under ``check_interval_seconds`` — identical reasoning to the WU
#: publisher's ``MIN_CHECK_INTERVAL_SECONDS``: a "check" here is just a
#: local file read, not a call to CWOP itself (which only happens when the
#: file actually holds a new reading), so this is purely a sanity floor
#: against a fat-fingered config value, not a rate limit on CWOP traffic.
MIN_CHECK_INTERVAL_SECONDS = 10

#: CWOP's documented convention for a station ID that isn't a licensed
#: amateur-radio callsign: use passcode ``-1`` rather than a computed one.
#: See :func:`calc_passcode` and cwop/README.md's "Station ID and
#: passcode" for the alternative, for stations that do have a callsign.
UNVERIFIED_PASSCODE = "-1"


class ConfigError(Exception):
    """Raised for any problem loading or validating the config file.

    A single exception type, same reasoning as every other daemon's
    ``ConfigError`` in this repo: every call site treats all config
    problems identically (log as ERROR, refuse to start).
    """


def config_path():
    """Returns the config file path to use for this process.

    Returns:
        str: The value of the ``SENSECAP_CWOP_PUBLISHER_CONFIG``
        environment variable if set, otherwise :data:`DEFAULT_CONFIG_PATH`.
    """
    return os.environ.get("SENSECAP_CWOP_PUBLISHER_CONFIG") or DEFAULT_CONFIG_PATH


def calc_passcode(callsign):
    """Computes the standard APRS-IS passcode for an amateur-radio callsign.

    This is the widely-published checksum algorithm used throughout the
    APRS software ecosystem (Xastir, APRSISCE/32, YAAC, and many others)
    to derive a login passcode from a licensed operator's own callsign —
    it isn't a secret or a credential issued by CWOP, just a fixed
    function of the callsign text itself, which is why any APRS-IS client
    can compute it locally rather than looking it up. It exists purely so
    a station identified by a real amateur-radio callsign can log in as
    "verified" (see ``aprs_client.publish``'s "unverified" warning) — a
    CWOP-issued, non-ham station ID should use :data:`UNVERIFIED_PASSCODE`
    instead, per cwop/README.md's "Station ID and passcode".

    Args:
        callsign (str): An amateur-radio callsign, with or without an
            SSID suffix (e.g. ``"N0CALL-1"``) — the SSID, if present, is
            stripped before computing, since the passcode is defined over
            the base callsign only.

    Returns:
        int: The passcode APRS-IS expects for this callsign's ``pass``
        login field.
    """
    base_callsign = callsign.split("-")[0].upper()
    code = 0x73E2
    for index, char in enumerate(base_callsign):
        code ^= ord(char) << 8 if index % 2 == 0 else ord(char)
    return code & 0x7FFF


def load_config(path=None):
    """Loads, validates, and returns this daemon's configuration.

    Args:
        path (str | None): Config file path to read. Defaults to
            :func:`config_path` when not given.

    Returns:
        dict: With keys:
            ``host`` (str): APRS-IS server hostname.
            ``port`` (int): APRS-IS server TCP port.
            ``station_id`` (str): CWOP station ID / APRS callsign.
            ``passcode`` (str): APRS-IS login passcode (verbatim string —
                it's transmitted as text and may legitimately be
                :data:`UNVERIFIED_PASSCODE`, so this is never parsed as a
                number).
            ``latitude`` (float): Station latitude, decimal degrees,
                already validated to be within [-90, 90].
            ``longitude`` (float): Station longitude, decimal degrees,
                already validated to be within [-180, 180].
            ``check_interval_seconds`` (int): Requested check interval,
                already validated to be >=
                :data:`MIN_CHECK_INTERVAL_SECONDS`.

    Raises:
        ConfigError: If the file is missing, missing a required section/
            key, specifies a non-numeric or out-of-range latitude/
            longitude/port, or specifies a check interval below the
            allowed minimum.
    """
    resolved_path = path or config_path()

    parser = configparser.ConfigParser()
    if not parser.read(resolved_path):
        raise ConfigError(
            f"Missing config file at {resolved_path}. Run the installer "
            "(daemons/publishers/cwop/installer/install.sh), or copy "
            "daemons/publishers/cwop/installer/config.ini.example there by hand "
            "and fill in your CWOP station details."
        )

    if "cwop" not in parser:
        raise ConfigError(f"{resolved_path} is missing the [cwop] section")
    if "publisher" not in parser:
        raise ConfigError(f"{resolved_path} is missing the [publisher] section")

    cwop = parser["cwop"]
    publisher = parser["publisher"]

    try:
        result = {
            "host": cwop.get("host", DEFAULT_HOST),
            "station_id": cwop["station_id"],
            "passcode": cwop.get("passcode", UNVERIFIED_PASSCODE),
        }
    except KeyError as exc:
        raise ConfigError(f"{resolved_path} is missing required key: {exc}") from exc

    try:
        result["port"] = int(cwop.get("port", DEFAULT_PORT))
    except ValueError as exc:
        raise ConfigError(f"{resolved_path}: port must be an integer: {exc}") from exc

    try:
        latitude_raw = cwop["latitude"]
        longitude_raw = cwop["longitude"]
    except KeyError as exc:
        raise ConfigError(f"{resolved_path} is missing required key: {exc}") from exc

    try:
        result["latitude"] = float(latitude_raw)
        result["longitude"] = float(longitude_raw)
    except ValueError as exc:
        raise ConfigError(
            f"{resolved_path}: latitude/longitude must be decimal numbers: {exc}"
        ) from exc

    if not -90 <= result["latitude"] <= 90:
        raise ConfigError(
            f"{resolved_path}: latitude ({result['latitude']}) must be between -90 and 90"
        )
    if not -180 <= result["longitude"] <= 180:
        raise ConfigError(
            f"{resolved_path}: longitude ({result['longitude']}) must be between -180 and 180"
        )

    interval_raw = publisher.get("check_interval_seconds", str(DEFAULT_CHECK_INTERVAL_SECONDS))
    try:
        interval_seconds = int(interval_raw)
    except ValueError as exc:
        raise ConfigError(
            f"{resolved_path}: check_interval_seconds must be an integer, got {interval_raw!r}"
        ) from exc

    if interval_seconds < MIN_CHECK_INTERVAL_SECONDS:
        raise ConfigError(
            f"{resolved_path}: check_interval_seconds ({interval_seconds}) is below the "
            f"minimum of {MIN_CHECK_INTERVAL_SECONDS} seconds"
        )

    result["check_interval_seconds"] = interval_seconds
    return result
