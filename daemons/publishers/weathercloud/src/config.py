#!/usr/bin/env python3
"""Configuration loading for the SenseCAP Weathercloud Publisher.

Same ``configparser``-based ``.ini`` file and single ``ConfigError`` as
the other publishers' ``config.py``, carrying the device's Weathercloud ID
and key (from app.weathercloud.net -> Devices -> the device's settings ->
Link device) and the upload interval Weathercloud's plan allows.

Config file location: by default
``/etc/sensecap-weather/weathercloud_publisher.ini``; override with the
``SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG`` environment variable.
"""
import configparser
import os

#: Default location of this daemon's config file once installed.
DEFAULT_CONFIG_PATH = "/etc/sensecap-weather/weathercloud_publisher.ini"

#: Weathercloud's device-upload endpoint (see ``weathercloud_client.py``),
#: used when the .ini doesn't override it. Plain HTTP, as every known
#: uploader uses it.
DEFAULT_HOST = "http://api.weathercloud.net/v01/set"

#: How often, in seconds, to check ``/var/tmp/SenseCAP.data``, by default.
DEFAULT_CHECK_INTERVAL_SECONDS = 60

#: Floor under ``check_interval_seconds`` — guards against a busy loop.
MIN_CHECK_INTERVAL_SECONDS = 10

#: Shortest gap between uploads, in seconds, by default: 600 (10 minutes),
#: what Weathercloud's free Basic and Plus plans accept.
DEFAULT_UPLOAD_INTERVAL_SECONDS = 600

#: Floor under ``upload_interval_seconds``: 60, what the Pro and Premium
#: plans accept.
MIN_UPLOAD_INTERVAL_SECONDS = 60


class ConfigError(Exception):
    """Raised for any problem loading or validating the config file."""


def config_path():
    """Returns the config file path to use for this process.

    Returns:
        str: ``SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG`` if set, otherwise
        :data:`DEFAULT_CONFIG_PATH`.
    """
    return os.environ.get("SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG") or DEFAULT_CONFIG_PATH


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


def load_config(path=None):
    """Loads, validates, and returns this daemon's configuration.

    Args:
        path (str | None): Config file path; defaults to :func:`config_path`.

    Returns:
        dict: With keys ``host`` (str), ``weathercloud_id`` (str),
        ``weathercloud_key`` (str), ``check_interval_seconds`` (int, >=
        :data:`MIN_CHECK_INTERVAL_SECONDS`) and ``upload_interval_seconds``
        (int, >= :data:`MIN_UPLOAD_INTERVAL_SECONDS`).

    Raises:
        ConfigError: If the file, a section or a required key is missing,
            or an interval is malformed or too short.
    """
    resolved_path = path or config_path()
    parser = configparser.ConfigParser()
    if not parser.read(resolved_path):
        raise ConfigError(
            f"Missing config file at {resolved_path}. Run the installer "
            "(daemons/publishers/weathercloud/installer/install.sh), or copy "
            "daemons/publishers/weathercloud/installer/config.ini.example "
            "there by hand and fill in your Weathercloud ID and key."
        )
    for name in ("weathercloud", "publisher"):
        if name not in parser:
            raise ConfigError(f"{resolved_path} is missing the [{name}] section")
    weathercloud, publisher = parser["weathercloud"], parser["publisher"]
    try:
        result = {
            "host": weathercloud.get("host", DEFAULT_HOST),
            "weathercloud_id": weathercloud["weathercloud_id"],
            "weathercloud_key": weathercloud["weathercloud_key"],
        }
    except KeyError as exc:
        raise ConfigError(f"{resolved_path} is missing required key: {exc}") from exc
    result["check_interval_seconds"] = _int_option(
        publisher, "check_interval_seconds", DEFAULT_CHECK_INTERVAL_SECONDS, MIN_CHECK_INTERVAL_SECONDS, resolved_path
    )
    result["upload_interval_seconds"] = _int_option(
        publisher, "upload_interval_seconds", DEFAULT_UPLOAD_INTERVAL_SECONDS, MIN_UPLOAD_INTERVAL_SECONDS, resolved_path
    )
    return result
