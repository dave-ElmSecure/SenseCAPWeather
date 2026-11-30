#!/usr/bin/env python3
"""SenseCAP OpenWeatherMap Publisher daemon — see
daemons/publishers/openweathermap/README.md and REQUIREMENTS.md.

Watches the data file the SenseCAP Poller writes
(``/var/tmp/SenseCAP.data`` — see ``daemons/poller/README.md``'s "Output
data file") and, whenever it holds a reading newer than the last one this
daemon published, maps it to OpenWeatherMap's metric measurement fields
(``unit_conversion.py``) and uploads it (``owm_client.py``).

Same fixed-interval check loop as the Weather Underground publisher's
``publisher.py`` (a check is a cheap local file read), with these
OpenWeatherMap rules layered on top:
    * Station ID: measurements are sent against the station's
      OpenWeatherMap ID. If the config sets none, the first check
      registers the station (``owm_client.register_station``) and the ID
      is remembered in ``<status dir>/sensecap-owm-publisher.station.json``,
      so it's registered once, not on every start.
    * Rate limit: :class:`RateLimit` holds new readings back until
      ``upload_interval_seconds`` after the last accepted upload.
    * Age limit: a reading older than :data:`MAX_OBSERVATION_AGE_SECONDS`
      (the poller has stopped) is logged once and marked handled rather
      than sent as if it were current.
Otherwise the same timestamp-driven rules as the WU publisher: a new
reading is published; an unchanged one (or a missing/unreadable file) is
skipped; a failed publish leaves the last-published marker alone so the
same reading is retried on the next check.

Run directly from the command line (``python3 publisher.py``) for local/
foreground use — daemons/REQUIREMENTS.md point 2 of the general
requirements. Installed via systemd (see
``daemons/publishers/openweathermap/installer/
sensecap-owm-publisher.service``), which — like the poller's unit — just
runs this same script in the foreground (``Type=simple``); this script
never forks or detaches on its own.
"""
import argparse
import json
import os
import signal
import sys
import tempfile
import time

# Make both this daemon's own modules and the shared daemons/include/src
# modules importable regardless of the current working directory. Computed
# relative to this file (not the cwd), same approach as
# daemons/poller/src/poller.py — but one directory level deeper, since
# this daemon's src/ lives at daemons/publishers/openweathermap/src
# rather than daemons/poller/src.
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
_INCLUDE_SRC_DIR = os.path.normpath(
    os.path.join(_SRC_DIR, "..", "..", "..", "include", "src")
)
sys.path.insert(0, _SRC_DIR)
sys.path.insert(0, _INCLUDE_SRC_DIR)

import config  # noqa: E402  (see sys.path setup above)
import unit_conversion  # noqa: E402
import owm_client  # noqa: E402
import daemon_logging  # noqa: E402
import daemon_status  # noqa: E402

#: Name used for this daemon's log file, status file, and log lines —
#: shared as one constant so all three stay in lockstep with each other
#: and with the systemd unit name. Follows the same "sensecap-<role>"
#: naming as the poller's "sensecap-poller".
DAEMON_NAME = "sensecap-owm-publisher"

#: The file the SenseCAP Poller writes (poller/REQUIREMENTS.md point 5)
#: and this daemon watches. Fixed, not configurable — same reasoning as
#: poller.py's own DATA_FILE_PATH constant: the contract between the two
#: daemons shouldn't be able to drift apart via a local config edit on
#: just one side. This daemon only ever reads this file; it never writes
#: or deletes it — that file belongs to the poller.
DATA_FILE_PATH = "/var/tmp/SenseCAP.data"

#: Well-known log directory, shared with every other SenseCAP Weather
#: daemon on the host (see daemons/poller/src/poller.py's identical
#: constant for the full reasoning) — distinguished from the poller's own
#: log file purely by DAEMON_NAME. install.sh creates/chowns this before
#: the daemon ever runs; override for a non-installed/local run via
#: SENSECAP_OWM_PUBLISHER_LOG_DIR (see log_dir() below).
DEFAULT_LOG_DIR = "/var/log/sensecap-weather"

#: Where StatusTracker persists sensecap-owm-publisher.status.json, and
#: where this daemon's own "what did we last publish" marker (see
#: _state_path() below) lives. /var/tmp is world-writable on both Ubuntu
#: and macOS, same as the poller's equivalent constant.
DEFAULT_STATUS_DIR = "/var/tmp"


#: Oldest reading worth uploading, in seconds before now: 2 hours.
MAX_OBSERVATION_AGE_SECONDS = 2 * 3600


class RateLimit:
    """When this daemon may next upload to OpenWeatherMap (in memory only).

    Attributes:
        interval_seconds (int): Shortest gap between uploads
            (``upload_interval_seconds`` from the config).
        not_before (float): Epoch seconds before which no upload is sent;
            0 until the first upload.
    """

    def __init__(self, interval_seconds):
        """Starts with no hold.

        Args:
            interval_seconds (int): Shortest gap between uploads, seconds.
        """
        self.interval_seconds = interval_seconds
        self.not_before = 0.0

    def record_accepted(self, now):
        """Holds further uploads for `interval_seconds` after an accepted one.

        Args:
            now (float): Epoch seconds when the upload was accepted.
        """
        self.not_before = now + self.interval_seconds


def log_dir():
    """Returns the directory to write log files into.

    See ``daemons/poller/src/poller.py``'s ``log_dir()`` for the full
    reasoning — identical here, just under a different environment
    variable name so the two daemons can be pointed at different scratch
    directories independently during local development.

    Returns:
        str: The resolved log directory path.
    """
    return os.environ.get("SENSECAP_OWM_PUBLISHER_LOG_DIR") or DEFAULT_LOG_DIR


def status_dir():
    """Returns the directory to persist status/state JSON files into.

    See ``daemons/poller/src/poller.py``'s ``status_dir()`` for the full
    reasoning.

    Returns:
        str: The resolved status directory path.
    """
    return os.environ.get("SENSECAP_OWM_PUBLISHER_STATUS_DIR") or DEFAULT_STATUS_DIR


class _ShutdownRequested(Exception):
    """Internal signal used to unwind the check loop on SIGTERM/SIGINT."""


def _install_signal_handlers():
    """Registers SIGTERM/SIGINT handlers that raise _ShutdownRequested.

    Identical in purpose to ``daemons/poller/src/poller.py``'s function of
    the same name — see its docstring.
    """

    def _handler(signum, _frame):
        raise _ShutdownRequested(signal.Signals(signum).name)

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)


class DataFileError(Exception):
    """Raised when DATA_FILE_PATH can't be read as valid poller output.

    Covers "doesn't exist yet" (the poller hasn't run/written a reading
    yet), general OS-level read failures, and "exists but isn't the shape
    this daemon expects" (not JSON, or missing the fields it needs) — from
    the check loop's point of view all three mean the same thing: skip
    this check and try again next interval, so they're collapsed into one
    exception type, same as ``sensecap_client.TelemetryError`` does for the
    poller's own analogous set of "no usable data this cycle" cases.
    """


def _read_data_file():
    """Reads and validates the poller's data file.

    Returns:
        tuple[int, list]: ``(timestamp_ms, data)`` — the reading's own
        timestamp (epoch milliseconds, as the poller wrote it) and its
        verbatim SenseCAP ``data`` array, ready for
        ``unit_conversion.convert_readings_to_owm_fields``.

    Raises:
        DataFileError: If the file doesn't exist, can't be read, isn't
            valid JSON, or is missing the ``timestamp_ms``/``data`` fields
            the poller's own writer (``poller.py``'s
            ``_write_data_file()``) always includes.
    """
    try:
        with open(DATA_FILE_PATH, encoding="utf-8") as handle:
            envelope = json.load(handle)
    except FileNotFoundError as exc:
        raise DataFileError(
            f"{DATA_FILE_PATH} does not exist yet — has the SenseCAP Poller run at least once?"
        ) from exc
    except OSError as exc:
        raise DataFileError(f"Could not read {DATA_FILE_PATH}: {exc}") from exc
    except ValueError as exc:
        raise DataFileError(f"{DATA_FILE_PATH} is not valid JSON: {exc}") from exc

    try:
        timestamp_ms = int(envelope["timestamp_ms"])
        data = envelope["data"]
    except (KeyError, TypeError, ValueError) as exc:
        raise DataFileError(f"{DATA_FILE_PATH} is missing an expected field: {exc}") from exc

    return timestamp_ms, data


def _state_path():
    """Returns the path this daemon persists its "last published" marker to.

    A small, dedicated JSON file — deliberately separate from
    ``daemon_status.StatusTracker``'s ``.status.json`` (which has a fixed
    shape shared by every daemon, documented in
    ``daemons/include/src/daemon_status.py``, and isn't meant to grow
    daemon-specific fields) and from ``DATA_FILE_PATH`` itself (which this
    daemon doesn't own — see its docstring above). Recovering this value
    at startup (see ``_read_last_published_timestamp_ms()``) is what lets
    a restart avoid immediately re-publishing a reading it already sent
    before the restart, mirroring ``poller.py``'s own
    ``_read_last_written_timestamp_ms()`` recovering *its* prior state
    from ``DATA_FILE_PATH`` at startup — the same idea, just against a
    file this daemon writes for itself instead of one it happens to own
    already.

    Returns:
        str: ``<status_dir()>/<DAEMON_NAME>.published.json``.
    """
    return os.path.join(status_dir(), f"{DAEMON_NAME}.published.json")


def _read_last_published_timestamp_ms():
    """Recovers the last-published reading's timestamp from disk.

    Returns:
        int | None: The ``last_published_timestamp_ms`` field from an
        existing, valid state file, or ``None`` if the file doesn't exist
        or can't be parsed (a first run, or a corrupted/foreign file, both
        just mean the next reading found gets published unconditionally —
        same "treat unparseable as unknown, not an error" approach as
        ``poller.py``'s ``_read_last_written_timestamp_ms()``).
    """
    try:
        with open(_state_path(), encoding="utf-8") as handle:
            state = json.load(handle)
        return int(state["last_published_timestamp_ms"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_last_published_timestamp_ms(timestamp_ms):
    """Atomically persists `timestamp_ms` as the last-published marker.

    Written to a temp file in the same directory and moved into place
    with ``os.replace``, same atomic-write approach as
    ``poller.py``'s ``_write_data_file()`` and
    ``daemon_status.StatusTracker._save()`` — so a concurrent reader (in
    practice, just this daemon's own next startup) never sees a partial
    write.

    Args:
        timestamp_ms (int): The reading timestamp that was just
            successfully published.
    """
    path = _state_path()
    directory = os.path.dirname(path)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".owm-publisher-state-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"last_published_timestamp_ms": timestamp_ms}, handle, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass


def _station_path():
    """Returns the path the registered station's ID is remembered in.

    Returns:
        str: ``<status_dir()>/<DAEMON_NAME>.station.json``.
    """
    return os.path.join(status_dir(), f"{DAEMON_NAME}.station.json")


def _read_registered_station_id():
    """Reads the station ID this daemon registered earlier, if any.

    Returns:
        str | None: The remembered ID, or ``None`` if none was saved (or the
        file is unreadable — the station is then registered again).
    """
    try:
        with open(_station_path(), encoding="utf-8") as handle:
            return str(json.load(handle)["station_id"]) or None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_registered_station_id(station_id):
    """Remembers a newly registered station's ID (temp file + ``os.replace``).

    Args:
        station_id (str): The OpenWeatherMap station ID.
    """
    path = _station_path()
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".owm-publisher-station-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"station_id": station_id}, handle, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def resolve_station_id(cfg, logger, status_tracker):
    """The station ID to send measurements against, registering one if needed.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Logger.
        status_tracker (daemon_status.StatusTracker): Updated by a registration.

    Returns:
        str: ``cfg["station_id"]`` if set; else the ID registered earlier;
        else a newly registered one (remembered for next time).

    Raises:
        owm_client.OwmPublishError: If registration was needed and failed.
    """
    if cfg["station_id"]:
        return cfg["station_id"]
    station_id = _read_registered_station_id()
    if station_id:
        return station_id
    station_id = owm_client.register_station(cfg, logger, status_tracker)
    _write_registered_station_id(station_id)
    logger.success(
        f"Registered OpenWeatherMap station {station_id!r} (external_id={cfg['external_id']!r}); "
        f"remembered in {_station_path()}"
    )
    return station_id


def _run_one_check(cfg, logger, status_tracker, last_published_timestamp_ms, rate_limit, now=None):
    """Checks the data file once and publishes it if it's new and allowed.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Logger for this cycle.
        status_tracker (daemon_status.StatusTracker): Status tracker for
            this cycle (also updated inside ``owm_client.publish`` ->
            ``http_client``).
        last_published_timestamp_ms (int | None): The reading timestamp
            already published (or skipped as too old) as of the previous
            check.
        rate_limit (RateLimit): The one instance owned by this process.
        now (float | None): Current epoch seconds; ``None`` (the default)
            means ``time.time()``. Tests pass a fixed value.

    Returns:
        int | None: The timestamp to remember for the next call —
        unchanged unless this check published (or skipped as too old) a
        new reading.
    """
    now = time.time() if now is None else now
    try:
        timestamp_ms, data = _read_data_file()
    except DataFileError as exc:
        logger.warning(f"Skipping this check: {exc}")
        return last_published_timestamp_ms

    if last_published_timestamp_ms is not None and timestamp_ms == last_published_timestamp_ms:
        logger.info(
            f"{DATA_FILE_PATH} reading unchanged (timestamp_ms={timestamp_ms}); "
            "nothing new to publish."
        )
        return last_published_timestamp_ms

    age_seconds = now - timestamp_ms / 1000
    if age_seconds > MAX_OBSERVATION_AGE_SECONDS:
        logger.warning(
            f"Not publishing reading timestamp_ms={timestamp_ms}: it is {age_seconds / 3600:.1f} h "
            f"old; readings over {MAX_OBSERVATION_AGE_SECONDS // 3600} h old are skipped. "
            "Is the SenseCAP Poller still running?"
        )
        _write_last_published_timestamp_ms(timestamp_ms)
        return timestamp_ms

    if now < rate_limit.not_before:
        logger.info(
            f"Holding reading timestamp_ms={timestamp_ms} for OpenWeatherMap's rate limit "
            f"({rate_limit.not_before - now:.0f} s left)."
        )
        return last_published_timestamp_ms

    owm_fields = unit_conversion.convert_readings_to_owm_fields(data)
    try:
        station_id = resolve_station_id(cfg, logger, status_tracker)
        response_text = owm_client.publish(cfg, logger, status_tracker, station_id, timestamp_ms, owm_fields)
    except owm_client.OwmPublishError as exc:
        logger.warning(
            f"Publish failed for reading timestamp_ms={timestamp_ms}, will retry next "
            f"check: {exc}"
        )
        return last_published_timestamp_ms

    rate_limit.record_accepted(now)
    logger.success(
        f"Published reading (timestamp_ms={timestamp_ms}, {len(owm_fields)} field(s): "
        f"{sorted(owm_fields)}) to OpenWeatherMap station {station_id!r}: {response_text}"
    )
    _write_last_published_timestamp_ms(timestamp_ms)
    return timestamp_ms


def _sleep_for(seconds):
    """Sleeps for `seconds`, waking early on shutdown.

    Same short-slices approach as ``poller.py``'s ``_sleep_until()`` (see
    its docstring) — the only difference is this one takes a duration
    rather than an absolute target time, since this daemon's check
    schedule is a plain fixed interval rather than one computed from the
    data itself.

    Args:
        seconds (int | float): How long to sleep, at most.
    """
    target = time.time() + seconds
    while True:
        remaining = target - time.time()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 1.0))


def main(argv=None):
    """Entry point: parses args, sets up logging/status, runs the check loop.

    Args:
        argv (list[str] | None): Argument vector to parse (defaults to
            ``sys.argv[1:]`` when ``None``).

    Returns:
        int: Process exit code (0 on a clean shutdown or completed
        ``--once`` run; 1 if the daemon could not even start, e.g. due to
        a config error).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--once",
        action="store_true",
        help="Check the data file exactly one time and exit, instead of looping "
        "forever. Useful for manual testing/verification; not used by the "
        "systemd unit.",
    )
    args = parser.parse_args(argv)

    logger = daemon_logging.DailyRotatingLogger(DAEMON_NAME, log_dir=log_dir())
    status_tracker = daemon_status.StatusTracker(DAEMON_NAME, status_dir=status_dir())
    status_tracker.record_start()
    logger.info(f"{DAEMON_NAME} starting (pid={os.getpid()})")

    try:
        cfg = config.load_config()
    except config.ConfigError as exc:
        logger.error(str(exc))
        status_tracker.record_error(str(exc))
        logger.close()
        return 1

    logger.info(
        f"Configured for OpenWeatherMap station_id={cfg['station_id'] or '(registered on first upload)'!r}, "
        f"upload_interval_seconds={cfg['upload_interval_seconds']}, "
        f"check_interval_seconds={cfg['check_interval_seconds']}, watching {DATA_FILE_PATH}"
    )

    _install_signal_handlers()
    last_published_timestamp_ms = _read_last_published_timestamp_ms()
    rate_limit = RateLimit(cfg["upload_interval_seconds"])

    try:
        while True:
            last_published_timestamp_ms = _run_one_check(
                cfg, logger, status_tracker, last_published_timestamp_ms, rate_limit
            )
            if args.once:
                break
            _sleep_for(cfg["check_interval_seconds"])
    except _ShutdownRequested as exc:
        logger.info(f"{DAEMON_NAME} stopping ({exc})")
    finally:
        logger.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
