#!/usr/bin/env python3
"""Configuration loading for the SenseCAP ntfy Notifier.

Same ``configparser``-based ``.ini`` file and "raise a single
``ConfigError`` for any problem" approach as every publisher's
``config.py``, carrying the ntfy server/topic to notify and the alert
thresholds instead of upload credentials.

Config file location: by default, ``/etc/sensecap-weather/notifier.ini``
— the same shared ``/etc/sensecap-weather`` root every other daemon's
``.ini`` lives in. Override the path with the ``SENSECAP_NOTIFIER_CONFIG``
environment variable.
"""
import configparser
import os

#: Default location of this daemon's config file once installed.
DEFAULT_CONFIG_PATH = "/etc/sensecap-weather/notifier.ini"

#: ntfy server used when notifier.ini doesn't name one: the public
#: https://ntfy.sh instance. A self-hosted server's base URL works the same.
DEFAULT_SERVER = "https://ntfy.sh"

#: ntfy message priorities, lowest to highest, as ntfy names them
#: (https://docs.ntfy.sh/publish/#message-priority). ``high`` makes the
#: phone app sound/vibrate even when the topic is otherwise quiet.
PRIORITIES = ("min", "low", "default", "high", "max", "urgent")

#: Priority used for alerts when notifier.ini doesn't set one.
DEFAULT_PRIORITY = "high"

#: Minutes without a new reading before the "not reporting" alert fires,
#: when notifier.ini doesn't override it: 30 (six missed reports at the
#: station's usual 5-minute interval — the same threshold the dashboards'
#: stale-reading warning uses).
DEFAULT_STALE_MINUTES = 30

#: Floor under ``stale_minutes``: SenseCAP itself only refreshes about
#: every 5 minutes and the poller at most every 6, so anything shorter
#: than 15 would alert on ordinary jitter.
MIN_STALE_MINUTES = 15

#: Hours between repeat notifications for a problem that is still going
#: on, when notifier.ini doesn't override it. 0 means notify once only.
DEFAULT_REMIND_HOURS = 12

#: How often, in seconds, to re-read /var/tmp/SenseCAP.data, when
#: notifier.ini doesn't override it.
DEFAULT_CHECK_INTERVAL_SECONDS = 60

#: Floor under ``check_interval_seconds`` — a sanity floor against a
#: fat-fingered value turning into a busy loop (a check is a local file read).
MIN_CHECK_INTERVAL_SECONDS = 10

#: Minutes between National Weather Service alert checks, when the
#: ``[nws]`` section doesn't override it. NWS refreshes alerts within a
#: minute or two of issuing them; 5 minutes is prompt without being a load.
DEFAULT_NWS_CHECK_MINUTES = 5

#: Floor under ``[nws] check_minutes`` — NWS asks clients not to poll the
#: same alert query more often than about once a minute.
MIN_NWS_CHECK_MINUTES = 2


class ConfigError(Exception):
    """Raised for any problem loading or validating the config file."""


def config_path():
    """Returns the config file path to use for this process.

    Returns:
        str: ``SENSECAP_NOTIFIER_CONFIG`` if set, otherwise
        :data:`DEFAULT_CONFIG_PATH`.
    """
    return os.environ.get("SENSECAP_NOTIFIER_CONFIG") or DEFAULT_CONFIG_PATH


def _int_option(section, name, default, minimum, path):
    """Reads one integer option, applying its default and minimum.

    Args:
        section (configparser.SectionProxy): The section holding it.
        name (str): The option name.
        default (int): Value used when the option is absent.
        minimum (int): Smallest allowed value.
        path (str): Config file path, for error messages.

    Returns:
        int: The validated value, >= `minimum`.

    Raises:
        ConfigError: If the value isn't an integer or is below `minimum`.
    """
    raw = section.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{path}: {name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{path}: {name} ({value}) is below the minimum of {minimum}")
    return value


def _bool_option(section, name, default, path):
    """Reads one yes/no option.

    Args:
        section (configparser.SectionProxy): The section holding it.
        name (str): The option name.
        default (bool): Value used when the option is absent.
        path (str): Config file path, for error messages.

    Returns:
        bool: The parsed value (configparser's yes/no, true/false, on/off, 1/0).

    Raises:
        ConfigError: If the value isn't one of those.
    """
    try:
        return section.getboolean(name, fallback=default)
    except ValueError as exc:
        raise ConfigError(f"{path}: {name} must be yes or no, got {section.get(name)!r}") from exc


def _coordinate(section, name, limit, path):
    """Reads a required latitude or longitude.

    Args:
        section (configparser.SectionProxy): The ``[nws]`` section.
        name (str): ``"latitude"`` or ``"longitude"``.
        limit (float): Largest magnitude allowed: 90 or 180.
        path (str): Config file path, for error messages.

    Returns:
        float: The value, within -`limit`..`limit`.

    Raises:
        ConfigError: If it's missing, not a number, or out of range.
    """
    raw = section.get(name, "").strip()
    if not raw:
        raise ConfigError(f"{path}: [nws] is enabled but {name} is missing")
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{path}: {name} must be a number, got {raw!r}") from exc
    if not -limit <= value <= limit:
        raise ConfigError(f"{path}: {name} ({value}) must be between -{limit} and {limit}")
    return value


def load_config(path=None):
    """Loads, validates, and returns this daemon's configuration.

    Args:
        path (str | None): Config file path to read; defaults to
            :func:`config_path`.

    Returns:
        dict: With keys:
            ``server`` (str): ntfy base URL, no trailing slash.
            ``topic`` (str): ntfy topic to publish to.
            ``token`` (str | None): ntfy access token, sent as a Bearer
                header, or ``None`` for an open topic.
            ``priority`` (str): One of :data:`PRIORITIES`.
            ``stale_minutes`` (int): >= :data:`MIN_STALE_MINUTES`.
            ``battery_alerts`` (bool): Alert on SenseCAP's low-battery flag.
            ``offline_alerts`` (bool): Alert when SenseCAP reports the
                station offline.
            ``recovery_notices`` (bool): Also notify when a problem clears.
            ``remind_hours`` (int): >= 0; 0 = never repeat.
            ``check_interval_seconds`` (int): >= :data:`MIN_CHECK_INTERVAL_SECONDS`.
            ``nws_alerts`` (bool): Whether to announce National Weather
                Service alerts. False when there's no ``[nws]`` section,
                so configs written before it existed keep working.
            ``nws_latitude``/``nws_longitude`` (float | None): The station's
                position, -90..90 / -180..180; None when ``nws_alerts`` is off.
            ``nws_check_minutes`` (int): >= :data:`MIN_NWS_CHECK_MINUTES`.
            ``nws_ended_notices`` (bool): Also notify when an alert ends.

    Raises:
        ConfigError: If the file or a required section/key is missing, or
            a value is out of range.
    """
    resolved_path = path or config_path()
    parser = configparser.ConfigParser()
    if not parser.read(resolved_path):
        raise ConfigError(
            f"Missing config file at {resolved_path}. Run the installer "
            "(daemons/notifier/installer/install.sh), or copy "
            "daemons/notifier/installer/config.ini.example there by hand "
            "and fill in your ntfy topic."
        )
    for name in ("ntfy", "alerts", "notifier"):
        if name not in parser:
            raise ConfigError(f"{resolved_path} is missing the [{name}] section")
    ntfy, alerts, notifier = parser["ntfy"], parser["alerts"], parser["notifier"]

    topic = ntfy.get("topic", "").strip()
    if not topic or topic == "YOUR_TOPIC":
        raise ConfigError(f"{resolved_path} is missing required key: 'topic'")
    if "/" in topic:
        raise ConfigError(f"{resolved_path}: topic must not contain '/', got {topic!r}")

    priority = ntfy.get("priority", DEFAULT_PRIORITY).strip().lower()
    if priority not in PRIORITIES:
        raise ConfigError(
            f"{resolved_path}: priority must be one of {', '.join(PRIORITIES)}, got {priority!r}"
        )

    nws = parser["nws"] if "nws" in parser else parser[configparser.DEFAULTSECT]
    nws_alerts = _bool_option(nws, "enabled", False, resolved_path)
    latitude = longitude = None
    if nws_alerts:
        latitude = _coordinate(nws, "latitude", 90, resolved_path)
        longitude = _coordinate(nws, "longitude", 180, resolved_path)

    return {
        "nws_alerts": nws_alerts,
        "nws_latitude": latitude,
        "nws_longitude": longitude,
        "nws_check_minutes": _int_option(nws, "check_minutes", DEFAULT_NWS_CHECK_MINUTES,
                                         MIN_NWS_CHECK_MINUTES, resolved_path),
        "nws_ended_notices": _bool_option(nws, "ended", True, resolved_path),
        "server": ntfy.get("server", DEFAULT_SERVER).strip().rstrip("/") or DEFAULT_SERVER,
        "topic": topic,
        "token": ntfy.get("token", "").strip() or None,
        "priority": priority,
        "stale_minutes": _int_option(alerts, "stale_minutes", DEFAULT_STALE_MINUTES, MIN_STALE_MINUTES, resolved_path),
        "battery_alerts": _bool_option(alerts, "battery_low", True, resolved_path),
        "offline_alerts": _bool_option(alerts, "offline", True, resolved_path),
        "recovery_notices": _bool_option(alerts, "recovery", True, resolved_path),
        "remind_hours": _int_option(alerts, "remind_hours", DEFAULT_REMIND_HOURS, 0, resolved_path),
        "check_interval_seconds": _int_option(
            notifier, "check_interval_seconds", DEFAULT_CHECK_INTERVAL_SECONDS,
            MIN_CHECK_INTERVAL_SECONDS, resolved_path,
        ),
    }
