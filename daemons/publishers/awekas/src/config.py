#!/usr/bin/env python3
"""Configuration loading for the SenseCAP AWEKAS Publisher.

Same ``configparser``-based ``.ini`` file and single ``ConfigError`` as
the other publishers' ``config.py``, carrying the AWEKAS data-account
username and password, the station's position (AWEKAS takes it with
every upload), the language code, and the upload interval.

Config file location: by default ``/etc/sensecap-weather/awekas_publisher.ini``;
override with the ``SENSECAP_AWEKAS_PUBLISHER_CONFIG`` environment variable.
"""
import configparser
import os

#: Default location of this daemon's config file once installed.
DEFAULT_CONFIG_PATH = "/etc/sensecap-weather/awekas_publisher.ini"

#: AWEKAS's upload endpoint (see ``awekas_client.py``), used when the .ini
#: doesn't override it. Plain HTTP, as weewx and other uploaders use it.
DEFAULT_HOST = "http://data.awekas.at/eingabe_pruefung.php"

#: Language code sent with each upload (field 14), when the .ini doesn't
#: set one: "en". AWEKAS also accepts e.g. "de".
DEFAULT_LANGUAGE = "en"

#: How often, in seconds, to check ``/var/tmp/SenseCAP.data``, by default.
DEFAULT_CHECK_INTERVAL_SECONDS = 60

#: Floor under ``check_interval_seconds`` — guards against a busy loop.
MIN_CHECK_INTERVAL_SECONDS = 10

#: Shortest gap between uploads, in seconds, by default: 300 (5 minutes).
DEFAULT_UPLOAD_INTERVAL_SECONDS = 300

#: Floor under ``upload_interval_seconds``: also 300 — AWEKAS asks that
#: uploads come no more often than every 5 minutes.
MIN_UPLOAD_INTERVAL_SECONDS = 300


class ConfigError(Exception):
    """Raised for any problem loading or validating the config file."""


def config_path():
    """Returns the config file path to use for this process.

    Returns:
        str: ``SENSECAP_AWEKAS_PUBLISHER_CONFIG`` if set, otherwise
        :data:`DEFAULT_CONFIG_PATH`.
    """
    return os.environ.get("SENSECAP_AWEKAS_PUBLISHER_CONFIG") or DEFAULT_CONFIG_PATH


def _int_option(section, name, default, minimum, path):
    """Reads one integer option with its default and minimum.

    Args:
        section (configparser.SectionProxy): The section holding it.
        name (str): The option name.
        default (int): Value used when the option is absent.
        minimum (int): Smallest allowed value.
        path (str): Config file path, for error messages.

    Returns:
        int: The validated value.

    Raises:
        ConfigError: If it isn't an integer or is below `minimum`.
    """
    raw = section.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{path}: {name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{path}: {name} ({value}) is below the minimum of {minimum} seconds")
    return value


def _coordinate(section, name, limit, path):
    """Reads a required latitude/longitude in decimal degrees.

    Args:
        section (configparser.SectionProxy): The section holding it.
        name (str): ``"latitude"`` or ``"longitude"``.
        limit (float): 90 or 180; the value must be within ±limit.
        path (str): Config file path, for error messages.

    Returns:
        float: The coordinate.

    Raises:
        ConfigError: If it's missing, not a number, or out of range.
    """
    raw = section.get(name, "").strip()
    if not raw:
        raise ConfigError(f"{path} is missing required key: {name!r}")
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{path}: {name} must be a number, got {raw!r}") from exc
    if not -limit <= value <= limit:
        raise ConfigError(f"{path}: {name} ({value}) must be between {-limit} and {limit}")
    return value


def load_config(path=None):
    """Loads, validates, and returns this daemon's configuration.

    Args:
        path (str | None): Config file path; defaults to :func:`config_path`.

    Returns:
        dict: With keys ``host`` (str), ``username`` (str), ``password``
        (str, plain — hashed by ``awekas_client``), ``latitude`` and
        ``longitude`` (float, decimal degrees), ``language`` (str),
        ``check_interval_seconds`` (int, >= :data:`MIN_CHECK_INTERVAL_SECONDS`)
        and ``upload_interval_seconds`` (int, >= :data:`MIN_UPLOAD_INTERVAL_SECONDS`).

    Raises:
        ConfigError: If the file, a section or a required key is missing,
            or an interval is malformed or too short.
    """
    resolved_path = path or config_path()
    parser = configparser.ConfigParser()
    if not parser.read(resolved_path):
        raise ConfigError(
            f"Missing config file at {resolved_path}. Run the installer "
            "(daemons/publishers/awekas/installer/install.sh), or copy "
            "daemons/publishers/awekas/installer/config.ini.example "
            "there by hand and fill in your AWEKAS username, password and position."
        )
    for name in ("awekas", "publisher"):
        if name not in parser:
            raise ConfigError(f"{resolved_path} is missing the [{name}] section")
    awekas, publisher = parser["awekas"], parser["publisher"]
    try:
        result = {
            "host": awekas.get("host", DEFAULT_HOST),
            "username": awekas["username"],
            "password": awekas["password"],
        }
    except KeyError as exc:
        raise ConfigError(f"{resolved_path} is missing required key: {exc}") from exc
    result["latitude"] = _coordinate(awekas, "latitude", 90, resolved_path)
    result["longitude"] = _coordinate(awekas, "longitude", 180, resolved_path)
    result["language"] = awekas.get("language", DEFAULT_LANGUAGE).strip() or DEFAULT_LANGUAGE
    result["check_interval_seconds"] = _int_option(
        publisher, "check_interval_seconds", DEFAULT_CHECK_INTERVAL_SECONDS, MIN_CHECK_INTERVAL_SECONDS, resolved_path
    )
    result["upload_interval_seconds"] = _int_option(
        publisher, "upload_interval_seconds", DEFAULT_UPLOAD_INTERVAL_SECONDS, MIN_UPLOAD_INTERVAL_SECONDS, resolved_path
    )
    return result
