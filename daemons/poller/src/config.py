#!/usr/bin/env python3
"""Configuration loading for the SenseCAP Poller daemon.

Mirrors the shape of ``apache/cgi-bin/_common.py``'s ``load_config()``
(same ``[sensecap]`` section, same keys) so the two implementations stay
easy to compare, but reads from an installed daemon's config file rather
than a path relative to the CGI scripts, and additionally carries the
``[poller]`` section (polling interval) that the Apache implementation
has no equivalent of.

Config file location: by default, ``/etc/sensecap-weather/poller.ini`` —
the installer (``daemons/poller/installer/install.sh``) creates this from
``daemons/poller/installer/config.ini.example``, prompts for credentials,
and locks its permissions down to the daemon's own unprivileged account.
Override the path with the ``SENSECAP_POLLER_CONFIG`` environment
variable, which is how the systemd unit installed by that script points
at it explicitly, and how this module is exercised in local development/
testing without needing to write to ``/etc``.
"""
import configparser
import os

#: Default location of the poller's config file once installed. See the
#: module docstring above for how it gets there and how to override it.
DEFAULT_CONFIG_PATH = "/etc/sensecap-weather/poller.ini"

#: Requirement (poller/REQUIREMENTS.md #8): the minimum allowed polling
#: interval is 6 minutes. Enforced both here (defense in depth for a
#: hand-edited config file) and by the installer's interactive prompt.
MIN_POLL_INTERVAL_SECONDS = 6 * 60

#: SenseCAP API host used when config.ini doesn't override it — matches
#: apache/cgi-bin/_common.py's DEFAULT_HOST.
DEFAULT_HOST = "https://sensecap.seeed.cc/openapi"


class ConfigError(Exception):
    """Raised for any problem loading or validating the config file.

    Kept as a single, simple exception type (rather than one class per
    failure mode) because every call site treats all config problems the
    same way: log it as an ERROR and refuse to start the poll loop.
    """


def config_path():
    """Returns the config file path to use for this process.

    Returns:
        str: The value of the ``SENSECAP_POLLER_CONFIG`` environment
        variable if set (used by the systemd unit and by tests/local
        runs), otherwise :data:`DEFAULT_CONFIG_PATH`.
    """
    return os.environ.get("SENSECAP_POLLER_CONFIG") or DEFAULT_CONFIG_PATH


def load_config(path=None):
    """Loads, validates, and returns the poller's configuration.

    Args:
        path (str | None): Config file path to read. Defaults to
            :func:`config_path` when not given.

    Returns:
        dict: With keys:
            ``host`` (str): SenseCAP API base URL, trailing slash
                stripped.
            ``device_eui`` (str): Device to poll.
            ``api_id`` (str): SenseCAP Application/API ID, for Basic auth.
            ``api_key`` (str): SenseCAP API key, for Basic auth.
            ``poll_interval_seconds`` (int): Requested polling interval,
                already validated to be >= :data:`MIN_POLL_INTERVAL_SECONDS`.

    Raises:
        ConfigError: If the file is missing or unparseable, is missing a
            required section/key, has a required credential key present
            but blank, or specifies a polling interval below the allowed
            minimum.
    """
    resolved_path = path or config_path()

    parser = configparser.ConfigParser()
    try:
        found = parser.read(resolved_path)
    except configparser.Error as exc:
        # A syntactically broken file is a config problem like any other:
        # report it as ConfigError so main() logs it and exits 1, rather
        # than letting configparser's own exception escape as a traceback.
        raise ConfigError(f"{resolved_path} could not be parsed: {exc}") from exc
    if not found:
        raise ConfigError(
            f"Missing config file at {resolved_path}. Run the installer "
            "(daemons/poller/installer/install.sh), or copy "
            "daemons/poller/installer/config.ini.example there by hand and "
            "fill in your SenseCAP credentials."
        )

    if "sensecap" not in parser:
        raise ConfigError(f"{resolved_path} is missing the [sensecap] section")
    if "poller" not in parser:
        raise ConfigError(f"{resolved_path} is missing the [poller] section")

    sensecap = parser["sensecap"]
    poller = parser["poller"]

    try:
        result = {
            "host": sensecap.get("host", DEFAULT_HOST).rstrip("/"),
            "device_eui": sensecap["device_eui"],
            "api_id": sensecap["api_id"],
            "api_key": sensecap["api_key"],
        }
    except KeyError as exc:
        raise ConfigError(f"{resolved_path} is missing required key: {exc}") from exc

    # A present-but-blank value (``device_eui =`` with nothing after it)
    # parses fine but would let the daemon start and then fail every
    # single poll with an opaque upstream error. Treat it the same way as
    # a missing key: refuse to start, and say which key is at fault.
    for key in ("device_eui", "api_id", "api_key"):
        if not result[key].strip():
            raise ConfigError(f"{resolved_path}: {key} is present but empty")
        result[key] = result[key].strip()

    try:
        interval_raw = poller["poll_interval_seconds"]
    except KeyError as exc:
        raise ConfigError(f"{resolved_path} is missing required key: {exc}") from exc

    try:
        interval_seconds = int(interval_raw)
    except ValueError as exc:
        raise ConfigError(
            f"{resolved_path}: poll_interval_seconds must be an integer, got {interval_raw!r}"
        ) from exc

    if interval_seconds < MIN_POLL_INTERVAL_SECONDS:
        raise ConfigError(
            f"{resolved_path}: poll_interval_seconds ({interval_seconds}) is below the "
            f"minimum of {MIN_POLL_INTERVAL_SECONDS} seconds (6 minutes)"
        )

    result["poll_interval_seconds"] = interval_seconds
    return result
