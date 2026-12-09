#!/usr/bin/env python3
"""SenseCAP MQTT Publisher daemon — see daemons/publishers/mqtt/README.md
and REQUIREMENTS.md.

Watches the data file the SenseCAP Poller writes (``/var/tmp/SenseCAP.data``
— see ``daemons/poller/README.md``'s "Output data file") and, whenever it
holds a reading newer than the last one published, turns it into Home
Assistant MQTT discovery configs plus one state message
(``ha_discovery.py``) and publishes them to an MQTT broker
(``mqtt_client.py``).

The same fixed-interval check loop and timestamp rules as the other
publishers' ``publisher.py``: a new reading is published; an unchanged one,
or a missing/unreadable file, is skipped; a failed publish leaves the
last-published marker alone so the same reading is retried next check.

Unlike the weather-service publishers there's no rate limit (the broker is
normally on the same machine, and a reading arrives at most every few
minutes) and no age limit: a reading that's hours old is still published,
with its real time on the "Last reading" entity, and Home Assistant's
``expire_after`` is what marks the measurements unavailable when the
station has gone quiet.

Run directly (``python3 publisher.py``) for foreground use; installed, the
systemd unit (``installer/sensecap-mqtt-publisher.service``) runs this same
script with ``Type=simple``. It never forks or detaches on its own.
"""
import argparse
import json
import os
import signal
import sys
import tempfile
import time

# Make this daemon's own modules and the shared daemons/include/src modules
# importable whatever the current directory, computed from this file's own
# location, the same as every other publisher.
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
_INCLUDE_SRC_DIR = os.path.normpath(os.path.join(_SRC_DIR, "..", "..", "..", "include", "src"))
sys.path.insert(0, _SRC_DIR)
sys.path.insert(0, _INCLUDE_SRC_DIR)

import config  # noqa: E402  (see sys.path setup above)
import daemon_logging  # noqa: E402
import daemon_status  # noqa: E402
import ha_discovery  # noqa: E402
import mqtt_client  # noqa: E402

#: Name used for this daemon's log file, status file, marker file and
#: systemd unit, kept in one constant so they can't drift apart.
DAEMON_NAME = "sensecap-mqtt-publisher"

#: The file the SenseCAP Poller writes and this daemon only ever reads.
#: Fixed, not configurable, like every other publisher's, so the contract
#: between the poller and its readers can't drift through one local edit.
DATA_FILE_PATH = "/var/tmp/SenseCAP.data"

#: The log directory every SenseCAP daemon on the host shares;
#: install.sh creates it. Override with SENSECAP_MQTT_PUBLISHER_LOG_DIR.
DEFAULT_LOG_DIR = "/var/log/sensecap-weather"

#: Where the status file and the last-published marker live. Override
#: with SENSECAP_MQTT_PUBLISHER_STATUS_DIR.
DEFAULT_STATUS_DIR = "/var/tmp"


def log_dir():
    """Returns the directory to write log files into.

    Returns:
        str: ``SENSECAP_MQTT_PUBLISHER_LOG_DIR`` if set, else
        :data:`DEFAULT_LOG_DIR`.
    """
    return os.environ.get("SENSECAP_MQTT_PUBLISHER_LOG_DIR") or DEFAULT_LOG_DIR


def status_dir():
    """Returns the directory for the status and marker files.

    Returns:
        str: ``SENSECAP_MQTT_PUBLISHER_STATUS_DIR`` if set, else
        :data:`DEFAULT_STATUS_DIR`.
    """
    return os.environ.get("SENSECAP_MQTT_PUBLISHER_STATUS_DIR") or DEFAULT_STATUS_DIR


class _ShutdownRequested(Exception):
    """Raised by the signal handler to unwind the loop on SIGTERM/SIGINT."""


def _install_signal_handlers():
    """Makes SIGTERM and SIGINT raise :class:`_ShutdownRequested`.

    So ``systemctl stop`` (SIGTERM) or Ctrl-C ends the daemon promptly,
    from inside its sleep, with the log closed cleanly.
    """

    def _handler(signum, _frame):
        raise _ShutdownRequested(signal.Signals(signum).name)

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)


class DataFileError(Exception):
    """Raised when DATA_FILE_PATH can't be read as valid poller output.

    "Doesn't exist yet", "can't be read" and "isn't the expected shape"
    all mean the same thing to the check loop — skip this check and try
    again next interval — so they share one exception type.
    """


def _read_data_file():
    """Reads and validates the poller's data file.

    Returns:
        dict: With keys ``timestamp_ms`` (int, epoch milliseconds),
        ``device_eui`` (str), ``data`` (SenseCAP's ``data`` array) and
        ``station_status`` (dict, or None when the poller couldn't get it).

    Raises:
        DataFileError: If the file is missing, unreadable, not JSON, or
            lacks ``timestamp_ms``, ``device_eui`` or ``data``.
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
        reading = {
            "timestamp_ms": int(envelope["timestamp_ms"]),
            "device_eui": str(envelope["device_eui"]),
            "data": envelope["data"],
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise DataFileError(f"{DATA_FILE_PATH} is missing an expected field: {exc}") from exc
    if not reading["device_eui"]:
        raise DataFileError(f"{DATA_FILE_PATH} has an empty device_eui")
    status = envelope.get("station_status")
    reading["station_status"] = status if isinstance(status, dict) else None
    return reading


def _state_path():
    """Returns where the last-published marker is kept.

    Returns:
        str: ``<status_dir()>/<DAEMON_NAME>.published.json`` — the same
        name and ``last_published_timestamp_ms`` field every publisher
        uses, which ``daemons/scripts/daemons_status.py`` reads.
    """
    return os.path.join(status_dir(), f"{DAEMON_NAME}.published.json")


def _read_last_published_timestamp_ms():
    """Recovers the last-published reading's timestamp from disk.

    Returns:
        int | None: The stored timestamp, or None if there's no marker or
        it can't be parsed (then the next reading is simply published).
    """
    try:
        with open(_state_path(), encoding="utf-8") as handle:
            return int(json.load(handle)["last_published_timestamp_ms"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_last_published_timestamp_ms(timestamp_ms):
    """Atomically saves `timestamp_ms` as the last-published marker.

    Written to a temp file in the same directory and moved into place with
    ``os.replace``, so a reader never sees half a file.

    Args:
        timestamp_ms (int): The reading timestamp just published.
    """
    path = _state_path()
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".mqtt-publisher-state-",
                                    suffix=".tmp")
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


def _run_one_check(cfg, logger, status_tracker, last_published_timestamp_ms):
    """Checks the data file once and publishes it if it holds a new reading.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Logger for this check.
        status_tracker (daemon_status.StatusTracker): Updated by
            ``mqtt_client.publish_batch``.
        last_published_timestamp_ms (int | None): The reading already
            published as of the previous check.

    Returns:
        int | None: The timestamp to remember for the next check —
        unchanged unless this check published a new reading.
    """
    try:
        reading = _read_data_file()
    except DataFileError as exc:
        logger.warning(f"Skipping this check: {exc}")
        return last_published_timestamp_ms

    timestamp_ms = reading["timestamp_ms"]
    if last_published_timestamp_ms is not None and timestamp_ms == last_published_timestamp_ms:
        logger.info(f"{DATA_FILE_PATH} reading unchanged (timestamp_ms={timestamp_ms}); "
                    "nothing new to publish.")
        return last_published_timestamp_ms

    state = ha_discovery.build_state(timestamp_ms, reading["data"], reading["station_status"])
    messages = ha_discovery.build_messages(cfg, reading["device_eui"], state)
    try:
        mqtt_client.publish_batch(cfg, logger, status_tracker, messages)
    except mqtt_client.MQTTPublishError as exc:
        logger.warning(f"Publish failed for reading timestamp_ms={timestamp_ms}, will retry next "
                       f"check: {exc}")
        return last_published_timestamp_ms

    logger.success(
        f"Published reading (timestamp_ms={timestamp_ms}) to "
        f"{ha_discovery.state_topic(cfg, reading['device_eui'])}: {sorted(state)}"
    )
    _write_last_published_timestamp_ms(timestamp_ms)
    return timestamp_ms


def _sleep_for(seconds):
    """Sleeps for `seconds` in one-second slices, so a signal ends it promptly.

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
        argv (list[str] | None): Arguments to parse; ``sys.argv[1:]`` if None.

    Returns:
        int: 0 after a clean shutdown or a completed ``--once`` run; 1 if
        the daemon couldn't start (a config error).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--once",
        action="store_true",
        help="Check the data file one time and exit, instead of looping forever. "
        "For manual testing; not used by the systemd unit.",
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
        f"Configured for MQTT broker {cfg['host']}:{cfg['port']} (tls={cfg['tls']}, "
        f"user={cfg['username'] or '(none)'!r}), discovery prefix {cfg['discovery_prefix']!r}, "
        f"check_interval_seconds={cfg['check_interval_seconds']}, watching {DATA_FILE_PATH}"
    )

    _install_signal_handlers()
    last_published_timestamp_ms = _read_last_published_timestamp_ms()

    try:
        while True:
            last_published_timestamp_ms = _run_one_check(
                cfg, logger, status_tracker, last_published_timestamp_ms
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
