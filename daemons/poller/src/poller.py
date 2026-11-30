#!/usr/bin/env python3
"""SenseCAP Poller daemon — see daemons/poller/README.md and REQUIREMENTS.md.

Periodically polls the SenseCAP portal's ``view_latest_telemetry_data``
API (all measurements in one request — see ``sensecap_client.py``) for a
configured device, and writes the result to ``/var/tmp/SenseCAP.data`` for
other daemons on the same host to read.

Scheduling rules (poller/REQUIREMENTS.md points 9-12), applied once per
poll attempt:
    * On a successful poll whose data timestamp is *new* (different from
      the last one written): write the file, and schedule the next poll
      for ``<that timestamp> + <poll interval>`` — i.e. run again right
      around when SenseCAP is expected to have fresh data, rather than
      blindly every interval regardless of when the underlying reading
      actually changed.
    * On a successful poll whose data timestamp is *unchanged*: don't
      rewrite the file, and schedule the next poll for ``now + interval``.
    * On a failed poll (network error, non-2xx status, unparseable body):
      schedule the next poll for ``now + interval``.

Run directly from the command line (``python3 poller.py``) for local/
foreground use — daemons/REQUIREMENTS.md point 2 of the general
requirements. Installed via systemd (see
``daemons/poller/installer/sensecap-poller.service``), which also just
runs this same script in the foreground (``Type=simple``); systemd itself
handles backgrounding/supervision/start-at-boot, so this script never
forks or detaches on its own.
"""
import argparse
import json
import os
import signal
import sys
import tempfile
import time
from datetime import datetime, timezone

# Make both this daemon's own modules and the shared daemons/include/src
# modules importable regardless of the current working directory. Computed
# relative to this file (not the cwd) so it works whether launched by
# systemd (WorkingDirectory=this dir), by an operator from an arbitrary
# shell location, or in-place from a repo checkout without installing.
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
_INCLUDE_SRC_DIR = os.path.normpath(os.path.join(_SRC_DIR, "..", "..", "include", "src"))
sys.path.insert(0, _SRC_DIR)
sys.path.insert(0, _INCLUDE_SRC_DIR)

import config  # noqa: E402  (see sys.path setup above)
import sensecap_client  # noqa: E402
import daemon_logging  # noqa: E402
import daemon_status  # noqa: E402

#: Name used for this daemon's log file, status file, and log lines —
#: shared as one constant so all three stay in lockstep with each other
#: and with the systemd unit name.
DAEMON_NAME = "sensecap-poller"

#: Fixed per poller/REQUIREMENTS.md point 5 — deliberately not
#: configurable (unlike most paths in this codebase) so the contract with
#: other daemons reading this file can't drift via a local config edit.
DATA_FILE_PATH = "/var/tmp/SenseCAP.data"

#: Well-known log directory (daemons/REQUIREMENTS.md's "well known
#: temporary log directory (e.g. /var/log)"), in a subdirectory so this
#: daemon's unprivileged account can own it without needing write access
#: to /var/log itself. install.sh creates this (as root) and chowns it to
#: the service account before the daemon ever runs, so the installed
#: (systemd) path never hits a permissions problem here. Override with
#: log_dir() below for any other case — see its docstring.
DEFAULT_LOG_DIR = "/var/log/sensecap-weather"

#: Where StatusTracker persists sensecap-poller.status.json. /var/tmp
#: matches DATA_FILE_PATH's directory and is writable by an unprivileged
#: account without any installer-created directory needed, so unlike
#: DEFAULT_LOG_DIR this needs no override to work unprivileged out of the
#: box — status_dir() below exists mainly for symmetry/testing.
DEFAULT_STATUS_DIR = "/var/tmp"

#: Floor under any computed sleep duration, so a stale/clock-skewed
#: "next poll at" time (e.g. a data timestamp far in the past) can't turn
#: into a zero-delay busy loop hammering SenseCAP.
MIN_SLEEP_SECONDS = 5


def log_dir():
    """Returns the directory to write log files into.

    Defaults to :data:`DEFAULT_LOG_DIR`, which only an installed (root-run
    installer, systemd-managed) daemon can write to unprivileged, since
    ``/var/log`` itself isn't writable by ordinary accounts on either
    Ubuntu or macOS. For any other case — running this script directly
    from a checkout, running as a non-root user, running on macOS, running
    under a test harness — set ``SENSECAP_POLLER_LOG_DIR`` to a directory
    you can already write to (e.g. a directory under your home directory,
    or ``/tmp``); it's created automatically if missing.

    Returns:
        str: The resolved log directory path.
    """
    return os.environ.get("SENSECAP_POLLER_LOG_DIR") or DEFAULT_LOG_DIR


def status_dir():
    """Returns the directory to persist the status JSON file into.

    Defaults to :data:`DEFAULT_STATUS_DIR` (``/var/tmp``, world-writable
    on both Ubuntu and macOS, so — unlike :func:`log_dir` — this already
    works unprivileged with no override needed). Override with
    ``SENSECAP_POLLER_STATUS_DIR`` anyway, mainly to keep a local test run
    fully self-contained under one scratch directory alongside a
    :func:`log_dir` override.

    Returns:
        str: The resolved status directory path.
    """
    return os.environ.get("SENSECAP_POLLER_STATUS_DIR") or DEFAULT_STATUS_DIR


class _ShutdownRequested(Exception):
    """Internal signal used to unwind the poll loop on SIGTERM/SIGINT."""


def _install_signal_handlers():
    """Registers SIGTERM/SIGINT handlers that raise _ShutdownRequested.

    systemd sends SIGTERM to stop a ``Type=simple`` service; Ctrl-C sends
    SIGINT when run in the foreground from a terminal. Both are handled
    the same way: raise an exception that unwinds out of whatever sleep or
    request is in progress, so shutdown is prompt rather than waiting out
    the rest of the current poll interval.
    """

    def _handler(signum, _frame):
        raise _ShutdownRequested(signal.Signals(signum).name)

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)


def _read_last_written_timestamp_ms():
    """Recovers the last-written data timestamp from an existing data file.

    Called once at startup so a restarted daemon doesn't immediately
    rewrite (and re-timestamp) data it already wrote before a previous
    restart, and doesn't lose track of when it should next poll relative
    to the last known reading.

    Returns:
        int | None: The ``timestamp_ms`` field from an existing, valid
        ``/var/tmp/SenseCAP.data``, or ``None`` if the file doesn't exist
        or can't be parsed (treated as "no prior data known" rather than
        an error — a first run, or a corrupted/foreign file, both just
        mean the next successful poll gets written unconditionally).
    """
    try:
        with open(DATA_FILE_PATH, encoding="utf-8") as handle:
            existing = json.load(handle)
        return int(existing["timestamp_ms"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_data_file(payload, device_eui, timestamp_ms, station_status=None):
    """Atomically writes the polled telemetry to DATA_FILE_PATH.

    The file is written to a temporary path in the same directory and
    then moved into place with ``os.replace``, so any other daemon
    reading ``DATA_FILE_PATH`` concurrently always sees either the
    previous complete file or the new complete file — never a partial
    write (poller/REQUIREMENTS.md point 4: "written to a file accessible
    for read by other daemons").

    On-disk format (poller/REQUIREMENTS.md point 6 leaves this to our
    discretion): a small JSON envelope carrying the fields another daemon
    needs to reason about freshness (``device_eui``, ``timestamp``/
    ``timestamp_ms``, ``polled_at``) without re-deriving them, wrapped
    around SenseCAP's own ``data`` array verbatim (point 10: "the
    timestamp of the data ... shall be written to the file" — done as a
    top-level field rather than requiring a consumer to re-walk SenseCAP's
    nested point-list structure themselves, the way sensecap_client.py's
    latest_reading_time_ms() does).

    Args:
        payload (dict): Parsed ``view_latest_telemetry_data`` response
            body, as returned by ``sensecap_client.fetch_latest_telemetry``.
        device_eui (str): The device this data belongs to.
        timestamp_ms (int): The reading timestamp, epoch milliseconds, as
            found by ``sensecap_client.latest_reading_time_ms``.
        station_status (dict | None): The station's running status from
            ``sensecap_client.fetch_station_status`` (online, battery), as
            of this poll, written as the envelope's ``station_status``
            field; ``None`` (the status fetch failed) writes no such field.
    """
    timestamp_iso = (
        datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    envelope = {
        "device_eui": device_eui,
        "timestamp": timestamp_iso,
        "timestamp_ms": timestamp_ms,
        "polled_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace(
            "+00:00", "Z"
        ),
        "data": payload.get("data", []),
    }
    if station_status is not None:
        envelope["station_status"] = station_status

    directory = os.path.dirname(DATA_FILE_PATH)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".SenseCAP.data-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            # World-readable: other daemons on the host may run as
            # different unprivileged accounts (poller/REQUIREMENTS.md
            # point 4). Applied to the temp file's own descriptor
            # *before* os.replace, rather than to DATA_FILE_PATH
            # afterwards: mkstemp creates at 0600, so chmod-ing after
            # the rename would leave a brief window where the freshly-
            # published file is unreadable to exactly those accounts.
            os.fchmod(handle.fileno(), 0o644)
            json.dump(envelope, handle, indent=2)
            handle.write("\n")
        os.replace(tmp_path, DATA_FILE_PATH)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _run_one_poll(cfg, logger, status_tracker, last_timestamp_ms):
    """Executes a single poll attempt and decides when the next one is due.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Logger for this cycle.
        status_tracker (daemon_status.StatusTracker): Status tracker for
            this cycle (also updated deeper down, inside
            ``sensecap_client.fetch_latest_telemetry`` -> ``http_client``).
        last_timestamp_ms (int | None): The data timestamp written (or
            already known) as of the *previous* cycle, used to detect an
            unchanged reading (point 11).

    Returns:
        tuple[int | None, float]: ``(new_last_timestamp_ms, next_poll_at)``
        — the timestamp to remember for the next call (unchanged from the
        input unless a new reading was written), and the epoch-seconds
        time the next poll should run at.
    """
    now = time.time()
    try:
        payload, timestamp_ms = sensecap_client.fetch_latest_telemetry(
            cfg, logger, status_tracker
        )
    except sensecap_client.TelemetryError as exc:
        # Already logged/tracked inside fetch_latest_telemetry (or its
        # http_client call) — just decide the retry schedule (point 12).
        logger.warning(f"Poll failed, will retry in {cfg['poll_interval_seconds']}s: {exc}")
        return last_timestamp_ms, now + cfg["poll_interval_seconds"]

    if last_timestamp_ms is not None and timestamp_ms == last_timestamp_ms:
        # Unchanged reading (point 11): don't rewrite the file, and
        # schedule relative to *now*, not the (stale) reading timestamp.
        logger.info(
            f"Latest reading timestamp unchanged ({timestamp_ms}); not rewriting "
            f"{DATA_FILE_PATH}. Next poll in {cfg['poll_interval_seconds']}s."
        )
        return last_timestamp_ms, now + cfg["poll_interval_seconds"]

    # The station's online/battery status rides along with each new
    # reading for consumers like the ntfy notifier. Optional: a failed
    # status fetch is logged and the reading is written without it.
    try:
        station_status = sensecap_client.fetch_station_status(cfg, logger, status_tracker)
    except sensecap_client.StationStatusError as exc:
        logger.warning(f"Could not fetch the station's running status; writing the reading without it: {exc}")
        station_status = None

    _write_data_file(payload, cfg["device_eui"], timestamp_ms, station_status)
    logger.success(f"Wrote new reading (timestamp_ms={timestamp_ms}) to {DATA_FILE_PATH}")

    # Point 9: next poll = the reading's own timestamp + the interval, not
    # now + interval — so polling cadence tracks SenseCAP's own update
    # cadence instead of drifting independently of it.
    next_poll_at = (timestamp_ms / 1000) + cfg["poll_interval_seconds"]
    if next_poll_at < now + MIN_SLEEP_SECONDS:
        # The reading's timestamp is already older than one interval ago
        # (e.g. after a slow poll, or a device that reports historical
        # data) — scheduling from it as-is would mean polling again
        # immediately or in the past. Fall back to now + interval instead.
        logger.warning(
            f"Computed next-poll time from reading timestamp was in the past "
            f"({next_poll_at:.0f} vs now {now:.0f}); scheduling from now instead."
        )
        next_poll_at = now + cfg["poll_interval_seconds"]

    return timestamp_ms, next_poll_at


def _sleep_until(target_epoch_seconds):
    """Sleeps until ``target_epoch_seconds``, waking early on shutdown.

    Sleeps in short slices (rather than one long ``time.sleep()``) purely
    so a signal arriving mid-sleep is noticed promptly by Python's normal
    signal-handling (which only runs between bytecode instructions) — the
    actual shutdown itself is still driven by ``_install_signal_handlers``
    raising ``_ShutdownRequested``, which interrupts whichever slice is
    currently sleeping.

    Args:
        target_epoch_seconds (float): Epoch-seconds time to sleep until.
            If already in the past, returns immediately.
    """
    while True:
        remaining = target_epoch_seconds - time.time()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 1.0))


def main(argv=None):
    """Entry point: parses args, sets up logging/status, runs the poll loop.

    Args:
        argv (list[str] | None): Argument vector to parse (defaults to
            ``sys.argv[1:]`` when ``None``, the normal case — explicit
            values are used only by tests).

    Returns:
        int: Process exit code (0 on a clean shutdown or completed
        ``--once`` run; 1 if the daemon could not even start, e.g. due to
        a config error).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--once",
        action="store_true",
        help="Poll exactly one time and exit, instead of looping forever. "
        "Useful for manual testing/verification; not used by the systemd unit.",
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
        f"Configured for device_eui={cfg['device_eui']!r}, "
        f"poll_interval_seconds={cfg['poll_interval_seconds']}"
    )

    _install_signal_handlers()
    last_timestamp_ms = _read_last_written_timestamp_ms()

    try:
        while True:
            last_timestamp_ms, next_poll_at = _run_one_poll(
                cfg, logger, status_tracker, last_timestamp_ms
            )
            if args.once:
                break
            _sleep_until(next_poll_at)
    except _ShutdownRequested as exc:
        logger.info(f"{DAEMON_NAME} stopping ({exc})")
    finally:
        logger.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
