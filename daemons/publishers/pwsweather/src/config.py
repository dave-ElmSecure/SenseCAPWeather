#!/usr/bin/env python3
"""Configuration loading for the SenseCAP PWSWeather Publisher.

Mirrors the shape of ``daemons/poller/src/config.py`` (same
``configparser``-based ``.ini`` file, same "raise a single ``ConfigError``
for any problem" approach) so the two daemons' config-loading code stays
easy to compare, but carries PWSWeather PWS credentials/host
instead of SenseCAP ones, and a ``check_interval_seconds`` instead of a
``poll_interval_seconds`` (see ``publisher.py``'s module docstring for why
this is "how often to check the data file for a new reading" rather than
"how often to poll an upstream API" — a much cheaper operation, hence the
much lower default/minimum than the poller's).

Config file location: by default, ``/etc/sensecap-weather/pwsweather_publisher.ini``
— the same shared ``/etc/sensecap-weather`` config root the poller's
``poller.ini`` lives in (daemons/REQUIREMENTS.md's config/log directories
are host-wide, distinguished by file name, not per-daemon — see
``daemons/README.md``), just a different file within it. Override the path
with the ``SENSECAP_PWSWEATHER_PUBLISHER_CONFIG`` environment variable, same
purpose as the poller's ``SENSECAP_POLLER_CONFIG``.
"""
import configparser
import os

#: Default location of this daemon's config file once installed. See the
#: module docstring above for how it gets there and how to override it.
DEFAULT_CONFIG_PATH = "/etc/sensecap-weather/pwsweather_publisher.ini"

#: PWSWeather's PWS Upload Protocol endpoint, used when
#: pwsweather_publisher.ini doesn't override it. There is only the one (global)
#: endpoint, unlike SenseCAP's separate global/China portals.
DEFAULT_HOST = "https://www.pwsweather.com/pwsupdate/pwsupdate.php"

#: How often, in seconds, to check ``/var/tmp/SenseCAP.data`` for a reading
#: newer than the last one published, when pwsweather_publisher.ini doesn't
#: override it.
DEFAULT_CHECK_INTERVAL_SECONDS = 60

#: Floor under ``check_interval_seconds`` — unlike the poller's 6-minute
#: minimum (an upstream-API rate-limiting concern), a "check" here is just
#: a local file read, so this exists purely as a sanity floor against a
#: fat-fingered config value turning into a tight busy loop, not to protect
#: any remote service.
MIN_CHECK_INTERVAL_SECONDS = 10


class ConfigError(Exception):
    """Raised for any problem loading or validating the config file.

    A single exception type, same reasoning as
    ``daemons/poller/src/config.py``'s ``ConfigError``: every call site
    treats all config problems identically (log as ERROR, refuse to start).
    """


def config_path():
    """Returns the config file path to use for this process.

    Returns:
        str: The value of the ``SENSECAP_PWSWEATHER_PUBLISHER_CONFIG`` environment
        variable if set, otherwise :data:`DEFAULT_CONFIG_PATH`.
    """
    return os.environ.get("SENSECAP_PWSWEATHER_PUBLISHER_CONFIG") or DEFAULT_CONFIG_PATH


def load_config(path=None):
    """Loads, validates, and returns this daemon's configuration.

    Args:
        path (str | None): Config file path to read. Defaults to
            :func:`config_path` when not given.

    Returns:
        dict: With keys:
            ``host`` (str): PWS Upload Protocol endpoint URL.
            ``station_id`` (str): PWSWeather station ID.
            ``station_key`` (str): PWSWeather station key
                (a.k.a. password).
            ``check_interval_seconds`` (int): Requested check interval,
                already validated to be >=
                :data:`MIN_CHECK_INTERVAL_SECONDS`.

    Raises:
        ConfigError: If the file is missing, missing a required section/
            key, or specifies a check interval below the allowed minimum.
    """
    resolved_path = path or config_path()

    parser = configparser.ConfigParser()
    if not parser.read(resolved_path):
        raise ConfigError(
            f"Missing config file at {resolved_path}. Run the installer "
            "(daemons/publishers/pwsweather/installer/install.sh), or "
            "copy daemons/publishers/pwsweather/installer/config.ini.example "
            "there by hand and fill in your PWSWeather PWS credentials."
        )

    if "pwsweather" not in parser:
        raise ConfigError(f"{resolved_path} is missing the [pwsweather] section")
    if "publisher" not in parser:
        raise ConfigError(f"{resolved_path} is missing the [publisher] section")

    pwsweather = parser["pwsweather"]
    publisher = parser["publisher"]

    try:
        result = {
            "host": pwsweather.get("host", DEFAULT_HOST),
            "station_id": pwsweather["station_id"],
            "station_key": pwsweather["station_key"],
        }
    except KeyError as exc:
        raise ConfigError(f"{resolved_path} is missing required key: {exc}") from exc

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
