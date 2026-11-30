#!/usr/bin/env python3
"""Configuration loading for the SenseCAP OpenWeatherMap Publisher.

Same ``configparser``-based ``.ini`` file and single ``ConfigError`` as
the other publishers' ``config.py``. It carries an OpenWeatherMap API key
and either the station's OpenWeatherMap ID or what's needed to register
one (an external ID, a name and the station's position), plus the upload
interval.

Config file location: by default ``/etc/sensecap-weather/owm_publisher.ini``;
override with the ``SENSECAP_OWM_PUBLISHER_CONFIG`` environment variable.
"""
import configparser
import os

#: Default location of this daemon's config file once installed.
DEFAULT_CONFIG_PATH = "/etc/sensecap-weather/owm_publisher.ini"

#: Base URL of the Weather Stations API 3.0, used when the .ini doesn't
#: override it. ``/stations`` and ``/measurements`` hang off it.
DEFAULT_HOST = "https://api.openweathermap.org/data/3.0"

#: External ID (your own name for the station, shown in OWM's station
#: list) used when registering, if the .ini doesn't set one.
DEFAULT_EXTERNAL_ID = "sensecap-weather"

#: Station name used when registering, if the .ini doesn't set one.
DEFAULT_STATION_NAME = "SenseCAP Weather Station"

#: How often, in seconds, to check ``/var/tmp/SenseCAP.data``, by default.
DEFAULT_CHECK_INTERVAL_SECONDS = 60

#: Floor under ``check_interval_seconds`` — guards against a busy loop.
MIN_CHECK_INTERVAL_SECONDS = 10

#: Shortest gap between uploads, in seconds, by default: 300 (5 minutes,
#: the station's own report interval — OpenWeatherMap documents no limit).
DEFAULT_UPLOAD_INTERVAL_SECONDS = 300

#: Floor under ``upload_interval_seconds``: one upload a minute.
MIN_UPLOAD_INTERVAL_SECONDS = 60


class ConfigError(Exception):
    """Raised for any problem loading or validating the config file."""


def config_path():
    """Returns the config file path to use for this process.

    Returns:
        str: ``SENSECAP_OWM_PUBLISHER_CONFIG`` if set, otherwise
        :data:`DEFAULT_CONFIG_PATH`.
    """
    return os.environ.get("SENSECAP_OWM_PUBLISHER_CONFIG") or DEFAULT_CONFIG_PATH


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


def _float_option(section, name, low, high, path, default=None):
    """Reads one optional numeric option within a range.

    Args:
        section (configparser.SectionProxy): The section holding it.
        name (str): The option name.
        low (float): Smallest allowed value.
        high (float): Largest allowed value.
        path (str): Config file path, for error messages.
        default (float | None): Value used when the option is absent or blank.

    Returns:
        float | None: The value, or `default`.

    Raises:
        ConfigError: If it isn't a number or is outside ``[low, high]``.
    """
    raw = section.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{path}: {name} must be a number, got {raw!r}") from exc
    if not low <= value <= high:
        raise ConfigError(f"{path}: {name} ({value}) must be between {low} and {high}")
    return value


def load_config(path=None):
    """Loads, validates, and returns this daemon's configuration.

    Args:
        path (str | None): Config file path; defaults to :func:`config_path`.

    Returns:
        dict: With keys ``host`` (str), ``api_key`` (str), ``station_id``
        (str | None — ``None`` means "register one"), ``external_id``
        (str), ``station_name`` (str), ``latitude``/``longitude`` (float |
        None), ``altitude`` (float, metres, default 0),
        ``check_interval_seconds`` and ``upload_interval_seconds`` (int).

    Raises:
        ConfigError: If the file, a section or ``api_key`` is missing; if
            there's no ``station_id`` and no position to register with; or
            if a value is malformed or out of range.
    """
    resolved_path = path or config_path()
    parser = configparser.ConfigParser()
    if not parser.read(resolved_path):
        raise ConfigError(
            f"Missing config file at {resolved_path}. Run the installer "
            "(daemons/publishers/openweathermap/installer/install.sh), or copy "
            "daemons/publishers/openweathermap/installer/config.ini.example "
            "there by hand and fill in your OpenWeatherMap API key."
        )
    for name in ("openweathermap", "publisher"):
        if name not in parser:
            raise ConfigError(f"{resolved_path} is missing the [{name}] section")
    owm, publisher = parser["openweathermap"], parser["publisher"]

    api_key = owm.get("api_key", "").strip()
    if not api_key or api_key == "YOUR_API_KEY":
        raise ConfigError(f"{resolved_path} is missing required key: 'api_key'")
    result = {
        "host": owm.get("host", DEFAULT_HOST).strip().rstrip("/") or DEFAULT_HOST,
        "api_key": api_key,
        "station_id": owm.get("station_id", "").strip() or None,
        "external_id": owm.get("external_id", "").strip() or DEFAULT_EXTERNAL_ID,
        "station_name": owm.get("station_name", "").strip() or DEFAULT_STATION_NAME,
        "latitude": _float_option(owm, "latitude", -90, 90, resolved_path),
        "longitude": _float_option(owm, "longitude", -180, 180, resolved_path),
        "altitude": _float_option(owm, "altitude", -500, 9000, resolved_path, default=0.0),
        "check_interval_seconds": _int_option(
            publisher, "check_interval_seconds", DEFAULT_CHECK_INTERVAL_SECONDS,
            MIN_CHECK_INTERVAL_SECONDS, resolved_path,
        ),
        "upload_interval_seconds": _int_option(
            publisher, "upload_interval_seconds", DEFAULT_UPLOAD_INTERVAL_SECONDS,
            MIN_UPLOAD_INTERVAL_SECONDS, resolved_path,
        ),
    }
    if result["station_id"] is None and (result["latitude"] is None or result["longitude"] is None):
        raise ConfigError(
            f"{resolved_path}: set station_id, or latitude and longitude so the station can be registered"
        )
    return result
