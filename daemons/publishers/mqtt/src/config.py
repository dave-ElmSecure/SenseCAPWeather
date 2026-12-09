#!/usr/bin/env python3
"""Configuration loading for the SenseCAP MQTT Publisher.

Same ``configparser``-based ``.ini`` file and single ``ConfigError`` as
every other publisher's ``config.py`` (see the Windy publisher's), carrying
an MQTT broker's address and login plus the Home Assistant discovery
settings instead of a weather service's station credentials.

Config file location: by default ``/etc/sensecap-weather/mqtt_publisher.ini``,
in the ``/etc/sensecap-weather`` directory every daemon's ``.ini`` shares.
Override it with the ``SENSECAP_MQTT_PUBLISHER_CONFIG`` environment
variable.
"""
import configparser
import os
import re

#: Default location of this daemon's config file once installed.
DEFAULT_CONFIG_PATH = "/etc/sensecap-weather/mqtt_publisher.ini"

#: Broker host when the .ini doesn't give one: the same machine, which is
#: where Mosquitto runs alongside a Home Assistant Container install.
DEFAULT_HOST = "localhost"

#: MQTT's standard ports: 1883 for plain TCP, 8883 for TLS (IANA-assigned).
DEFAULT_PORT = 1883
DEFAULT_TLS_PORT = 8883

#: Client identifier sent in CONNECT when the .ini doesn't give one. Must
#: be unique among the broker's clients; a second process connecting with
#: the same id knocks the first off.
DEFAULT_CLIENT_ID = "sensecap-mqtt-publisher"

#: Home Assistant's default discovery prefix (its MQTT integration's
#: "discovery_prefix" option). Change only if Home Assistant's was changed.
DEFAULT_DISCOVERY_PREFIX = "homeassistant"

#: First segment of the state topic, ``<topic_prefix>/<eui>/state``.
DEFAULT_TOPIC_PREFIX = "sensecap"

#: Home Assistant device name when the .ini doesn't give one. Entity ids
#: are derived from it (e.g. ``sensor.sensecap_weather_station_temperature``).
DEFAULT_DEVICE_NAME = "SenseCAP Weather Station"

#: How often, in seconds, to check /var/tmp/SenseCAP.data for a new reading.
DEFAULT_CHECK_INTERVAL_SECONDS = 60

#: Floor under check_interval_seconds, against a fat-fingered value
#: turning the loop into a busy spin (a check is just a local file read).
MIN_CHECK_INTERVAL_SECONDS = 10

#: Seconds without a new reading after which Home Assistant marks the
#: measurement entities unavailable (each entity's ``expire_after``). The
#: station reports every 5 minutes, so 30 minutes means about six missed
#: readings in a row. 0 turns expiry off.
DEFAULT_EXPIRE_AFTER_SECONDS = 1800

#: Smallest non-zero expire_after allowed: below one 5-minute report
#: interval plus the poller's lag, entities would flicker to unavailable
#: between perfectly normal readings.
MIN_EXPIRE_AFTER_SECONDS = 600

#: What a topic prefix may contain: MQTT topic levels separated by "/",
#: with no wildcards ("+", "#"), no empty levels and no leading "$"
#: (reserved for broker-internal topics, MQTT 3.1.1 §4.7.2).
_TOPIC_PREFIX_PATTERN = re.compile(r"^[^/+#$\s][^+#\s]*$")


class ConfigError(Exception):
    """Raised for any problem loading or validating the config file.

    One type for every problem, as in the other publishers: each call
    site logs it as an ERROR and refuses to start.
    """


def config_path():
    """Returns the config file path to use for this process.

    Returns:
        str: ``SENSECAP_MQTT_PUBLISHER_CONFIG`` if set, otherwise
        :data:`DEFAULT_CONFIG_PATH`.
    """
    return os.environ.get("SENSECAP_MQTT_PUBLISHER_CONFIG") or DEFAULT_CONFIG_PATH


def _int_option(section, key, default, resolved_path):
    """Reads an integer option, with a default.

    Args:
        section (configparser.SectionProxy): The section to read.
        key (str): Option name.
        default (int): Value when the option is absent or blank.
        resolved_path (str): Config path, for the error message.

    Returns:
        int: The parsed value.

    Raises:
        ConfigError: If the value isn't an integer.
    """
    raw = section.get(key, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{resolved_path}: {key} must be an integer, got {raw!r}") from exc


def _validate_topic_prefix(value, key, resolved_path):
    """Checks a topic prefix is a usable MQTT topic, returning it unchanged.

    Args:
        value (str): The prefix, with any trailing "/" already removed.
        key (str): Option name, for the error message.
        resolved_path (str): Config path, for the error message.

    Returns:
        str: `value`.

    Raises:
        ConfigError: If `value` is empty, has an empty level ("a//b"),
            contains a wildcard or whitespace, or starts with "$" or "/".
    """
    if not _TOPIC_PREFIX_PATTERN.match(value) or "//" in value:
        raise ConfigError(
            f"{resolved_path}: {key} {value!r} is not a valid MQTT topic prefix "
            "(no wildcards, spaces, empty levels, or leading '/' or '$')"
        )
    return value


def load_config(path=None):
    """Loads, validates, and returns this daemon's configuration.

    Args:
        path (str | None): Config file to read; :func:`config_path` if None.

    Returns:
        dict: With keys:
            ``host`` (str): Broker host name or address.
            ``port`` (int): Broker port, 1-65535 (1883, or 8883 with TLS,
                if not given).
            ``tls`` (bool): Whether to connect over TLS.
            ``username`` / ``password`` (str): Broker login; "" for none.
            ``client_id`` (str): MQTT client identifier.
            ``discovery_prefix`` (str): Home Assistant discovery prefix.
            ``topic_prefix`` (str): First part of the state topic.
            ``device_name`` (str): Home Assistant device name.
            ``check_interval_seconds`` (int): >= MIN_CHECK_INTERVAL_SECONDS.
            ``expire_after_seconds`` (int): 0 (off) or
                >= MIN_EXPIRE_AFTER_SECONDS.

    Raises:
        ConfigError: If the file or a section is missing, or any value is
            out of range.
    """
    resolved_path = path or config_path()

    parser = configparser.ConfigParser(interpolation=None)
    if not parser.read(resolved_path):
        raise ConfigError(
            f"Missing config file at {resolved_path}. Run the installer "
            "(daemons/publishers/mqtt/installer/install.sh), or copy "
            "daemons/publishers/mqtt/installer/config.ini.example there by "
            "hand and fill in your MQTT broker's details."
        )
    for section in ("mqtt", "home_assistant", "publisher"):
        if section not in parser:
            raise ConfigError(f"{resolved_path} is missing the [{section}] section")

    mqtt = parser["mqtt"]
    home_assistant = parser["home_assistant"]
    publisher = parser["publisher"]

    tls_raw = mqtt.get("tls", "").strip().lower()
    if not tls_raw:
        tls = False
    elif tls_raw in configparser.ConfigParser.BOOLEAN_STATES:
        tls = configparser.ConfigParser.BOOLEAN_STATES[tls_raw]
    else:
        raise ConfigError(f"{resolved_path}: tls must be true or false, got {tls_raw!r}")

    host = mqtt.get("host", DEFAULT_HOST).strip() or DEFAULT_HOST
    port = _int_option(mqtt, "port", DEFAULT_TLS_PORT if tls else DEFAULT_PORT, resolved_path)
    if not 1 <= port <= 65535:
        raise ConfigError(f"{resolved_path}: port must be between 1 and 65535, got {port}")

    username = mqtt.get("username", "").strip()
    password = mqtt.get("password", "")
    if password and not username:
        raise ConfigError(f"{resolved_path}: password is set but username is empty "
                          "(MQTT only allows a password together with a user name)")

    client_id = mqtt.get("client_id", DEFAULT_CLIENT_ID).strip() or DEFAULT_CLIENT_ID

    discovery_prefix = _validate_topic_prefix(
        (home_assistant.get("discovery_prefix", DEFAULT_DISCOVERY_PREFIX).strip()
         or DEFAULT_DISCOVERY_PREFIX).rstrip("/"),
        "discovery_prefix", resolved_path)
    topic_prefix = _validate_topic_prefix(
        (home_assistant.get("topic_prefix", DEFAULT_TOPIC_PREFIX).strip()
         or DEFAULT_TOPIC_PREFIX).rstrip("/"),
        "topic_prefix", resolved_path)
    device_name = home_assistant.get("device_name", DEFAULT_DEVICE_NAME).strip() or DEFAULT_DEVICE_NAME

    expire_after = _int_option(home_assistant, "expire_after_seconds",
                               DEFAULT_EXPIRE_AFTER_SECONDS, resolved_path)
    if expire_after != 0 and expire_after < MIN_EXPIRE_AFTER_SECONDS:
        raise ConfigError(
            f"{resolved_path}: expire_after_seconds ({expire_after}) must be 0 (off) or at "
            f"least {MIN_EXPIRE_AFTER_SECONDS}"
        )

    interval = _int_option(publisher, "check_interval_seconds",
                           DEFAULT_CHECK_INTERVAL_SECONDS, resolved_path)
    if interval < MIN_CHECK_INTERVAL_SECONDS:
        raise ConfigError(
            f"{resolved_path}: check_interval_seconds ({interval}) is below the minimum of "
            f"{MIN_CHECK_INTERVAL_SECONDS} seconds"
        )

    return {
        "host": host,
        "port": port,
        "tls": tls,
        "username": username,
        "password": password,
        "client_id": client_id,
        "discovery_prefix": discovery_prefix,
        "topic_prefix": topic_prefix,
        "device_name": device_name,
        "check_interval_seconds": interval,
        "expire_after_seconds": expire_after,
    }
