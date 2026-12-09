#!/usr/bin/env python3
"""SenseCAP ntfy Notifier daemon — see daemons/notifier/README.md and
REQUIREMENTS.md.

Watches the data file the SenseCAP Poller writes (``/var/tmp/SenseCAP.data``
— see ``daemons/poller/README.md``'s "Output data file") and sends a push
notification through ntfy (https://ntfy.sh, or a self-hosted server) when
the station stops reporting, SenseCAP says it's offline, or its battery is
low — and, optionally, again when each of those clears. The rules are in
``alerts.py``; this module is the check loop around them. When the
``[nws]`` section enables it, the same loop also checks National Weather
Service alerts for the station's position every few minutes and announces
new and ended ones (see ``nws_watch.py``).

Like the publishers, a check is a cheap local file read on a fixed
interval. Unlike them it doesn't care whether the reading is new: it
re-evaluates every check, because "no new reading for 30 minutes" is
exactly what it is there to notice.

What has already been announced is persisted in
``<status dir>/sensecap-notifier.alerts.json``, so a restart doesn't
re-send an alert for a problem it already reported, and a failed send is
retried on the next check. The NWS alerts already announced are kept the
same way in ``<status dir>/sensecap-notifier.nws.json``.

Run directly from the command line (``python3 notifier.py``) for local/
foreground use, or under systemd (``installer/sensecap-notifier.service``),
which runs this same script in the foreground (``Type=simple``).
"""
import argparse
import json
import os
import signal
import sys
import tempfile
import time

# Make both this daemon's own modules and the shared daemons/include/src
# modules importable regardless of the current working directory —
# daemons/notifier/src sits two levels below daemons/, like the poller's src.
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
_INCLUDE_SRC_DIR = os.path.normpath(os.path.join(_SRC_DIR, "..", "..", "include", "src"))
sys.path.insert(0, _SRC_DIR)
sys.path.insert(0, _INCLUDE_SRC_DIR)

import alerts  # noqa: E402  (see sys.path setup above)
import config  # noqa: E402
import ntfy_client  # noqa: E402
import nws_watch  # noqa: E402
import daemon_logging  # noqa: E402
import daemon_status  # noqa: E402

#: Name used for this daemon's log file, status file, alert-state file and
#: systemd unit, kept in lockstep as one constant.
DAEMON_NAME = "sensecap-notifier"

#: The file the SenseCAP Poller writes and this daemon watches. Fixed, not
#: configurable — the same contract every publisher reads. Read only.
DATA_FILE_PATH = "/var/tmp/SenseCAP.data"

#: Well-known log directory shared with every other SenseCAP Weather
#: daemon; override for a local run with SENSECAP_NOTIFIER_LOG_DIR.
DEFAULT_LOG_DIR = "/var/log/sensecap-weather"

#: Where the status file and alert-state file live; override with
#: SENSECAP_NOTIFIER_STATUS_DIR.
DEFAULT_STATUS_DIR = "/var/tmp"


def log_dir():
    """Returns the directory to write log files into.

    Returns:
        str: ``SENSECAP_NOTIFIER_LOG_DIR`` if set, else :data:`DEFAULT_LOG_DIR`.
    """
    return os.environ.get("SENSECAP_NOTIFIER_LOG_DIR") or DEFAULT_LOG_DIR


def status_dir():
    """Returns the directory to persist status/state JSON files into.

    Returns:
        str: ``SENSECAP_NOTIFIER_STATUS_DIR`` if set, else :data:`DEFAULT_STATUS_DIR`.
    """
    return os.environ.get("SENSECAP_NOTIFIER_STATUS_DIR") or DEFAULT_STATUS_DIR


class _ShutdownRequested(Exception):
    """Internal signal used to unwind the check loop on SIGTERM/SIGINT."""


def _install_signal_handlers():
    """Registers SIGTERM/SIGINT handlers that raise _ShutdownRequested.

    Same approach as ``daemons/poller/src/poller.py``'s function of the
    same name: unwinding via an exception lets ``main()``'s ``finally``
    close the log cleanly.
    """

    def _handler(signum, _frame):
        raise _ShutdownRequested(signal.Signals(signum).name)

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)


def _read_data_file():
    """Reads the poller's data file.

    Returns:
        dict | None: ``{"timestamp_ms": int, "station_status": dict | None}``,
        or ``None`` if the file is missing, unreadable, not JSON, or has no
        usable ``timestamp_ms`` — all of which :func:`alerts.evaluate`
        treats as "nothing heard since this daemon started".
    """
    try:
        with open(DATA_FILE_PATH, encoding="utf-8") as handle:
            envelope = json.load(handle)
        return {
            "timestamp_ms": int(envelope["timestamp_ms"]),
            "station_status": envelope.get("station_status"),
        }
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _state_path():
    """Returns the path of the persisted station-alert state.

    Returns:
        str: ``<status_dir()>/<DAEMON_NAME>.alerts.json``.
    """
    return os.path.join(status_dir(), f"{DAEMON_NAME}.alerts.json")


def _nws_state_path():
    """Returns the path of the persisted NWS-alert state (see ``nws_watch``).

    Returns:
        str: ``<status_dir()>/<DAEMON_NAME>.nws.json``.
    """
    return os.path.join(status_dir(), f"{DAEMON_NAME}.nws.json")


def _read_state(path=None):
    """Loads a persisted state file.

    Args:
        path (str | None): The file; None = :func:`_state_path`.

    Returns:
        dict: The saved state, or ``{}`` if the file is missing or corrupt
        (a first run; at worst one notification is repeated).
    """
    try:
        with open(path or _state_path(), encoding="utf-8") as handle:
            state = json.load(handle)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(state, path=None):
    """Atomically persists a state file (temp file + ``os.replace``).

    Args:
        state (dict): The state to save.
        path (str | None): The file; None = :func:`_state_path`.
    """
    path = path or _state_path()
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".notifier-state-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _run_one_check(cfg, logger, status_tracker, state, started_at, now=None):
    """Evaluates the alert conditions once and sends whatever is due.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Logger for this check.
        status_tracker (daemon_status.StatusTracker): Updated by each send.
        state (dict): Alert state from the previous check.
        started_at (float): Epoch seconds this daemon started.
        now (float | None): Current epoch seconds; ``None`` = ``time.time()``.

    Returns:
        dict: The new alert state (also written to disk when it changed).
    """
    now = time.time() if now is None else now
    envelope = _read_data_file()
    current = alerts.evaluate(envelope, cfg, now, started_at)
    notes = alerts.plan(state, current, cfg, now)
    new_state = alerts.advance(state, current, now)

    for note in notes:
        try:
            ntfy_client.send(cfg, logger, status_tracker, note["title"], note["message"], note["tags"])
        except ntfy_client.NtfyError as exc:
            logger.warning(f"Could not send the {note['condition']} {note['kind']} notification; will retry next check: {exc}")
            continue
        alerts.record_sent(new_state, note, now)
        logger.success(f"Sent {note['condition']} {note['kind']} notification: {note['title']} — {note['message']}")

    alerts.close_unannounced(new_state, cfg)
    active = sorted(name for name, entry in current.items() if entry["active"])
    logger.info(f"Checked {DATA_FILE_PATH}: active conditions: {', '.join(active) or 'none'}")
    if new_state != state:
        _write_state(new_state)
    return new_state


def _run_nws_check(cfg, logger, status_tracker, state, now=None):
    """Checks the National Weather Service alerts once and sends what's due.

    A failed fetch leaves the state alone (so nothing is wrongly announced
    as ended) and is retried at the next NWS check; a failed send is
    retried the same way, since only delivered notifications are recorded.

    Args:
        cfg (dict): As returned by ``config.load_config()``, with ``nws_alerts`` on.
        logger (daemon_logging.DailyRotatingLogger): Logger for this check.
        status_tracker (daemon_status.StatusTracker): Updated by each request.
        state (dict): NWS state from the previous check (see ``nws_watch``).
        now (float | None): Current epoch seconds; None = ``time.time()``.

    Returns:
        dict: The new NWS state (also written to disk when it changed).
    """
    now = time.time() if now is None else now
    try:
        current = nws_watch.fetch(cfg, logger, status_tracker, now)
    except nws_watch.FetchError as exc:
        logger.warning(f"Could not check National Weather Service alerts; will retry: {exc}")
        return state
    notes, new_state = nws_watch.plan(state, current, cfg["nws_ended_notices"])
    for note in notes:
        try:
            ntfy_client.send(cfg, logger, status_tracker, note["title"], note["message"],
                             note["tags"], note["priority"])
        except ntfy_client.NtfyError as exc:
            logger.warning(f"Could not send the NWS {note['kind']} notification; will retry: {exc}")
            continue
        nws_watch.record_sent(new_state, note)
        logger.success(f"Sent NWS {note['kind']} notification: {note['title']}")
    events = ", ".join(alert["event"] for alert in current) or "none"
    logger.info(f"Checked NWS alerts: in force: {events}")
    if new_state != state:
        _write_state(new_state, _nws_state_path())
    return new_state


def _sleep_for(seconds):
    """Sleeps for `seconds` in 1-second slices, so a signal is acted on promptly.

    Args:
        seconds (int | float): How long to sleep, at most.
    """
    target = time.time() + seconds
    while True:
        remaining = target - time.time()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 1.0))


def _send_test(cfg, logger, status_tracker):
    """Sends one test notification, for checking the topic/token by hand.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Logger.
        status_tracker (daemon_status.StatusTracker): Updated by the send.

    Returns:
        int: 0 if ntfy accepted it, 1 otherwise.
    """
    try:
        ntfy_client.send(
            cfg, logger, status_tracker, "SenseCAP Weather test",
            "Test notification from the SenseCAP ntfy Notifier.", "white_check_mark",
        )
    except ntfy_client.NtfyError as exc:
        logger.failure(f"Test notification failed: {exc}")
        print(f"Test notification failed: {exc}", file=sys.stderr)
        return 1
    print("Test notification sent.")
    return 0


def main(argv=None):
    """Entry point: parses args, sets up logging/status, runs the check loop.

    Args:
        argv (list[str] | None): Arguments; ``None`` = ``sys.argv[1:]``.

    Returns:
        int: 0 on a clean shutdown, a completed ``--once`` run, or a
        delivered ``--test``; 1 on a config error or failed ``--test``.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true",
                        help="Check the data file one time and exit, instead of looping.")
    parser.add_argument("--test", action="store_true",
                        help="Send one test notification to the configured topic and exit.")
    args = parser.parse_args(argv)

    logger = daemon_logging.DailyRotatingLogger(DAEMON_NAME, log_dir=log_dir())
    status_tracker = daemon_status.StatusTracker(DAEMON_NAME, status_dir=status_dir())
    status_tracker.record_start()
    started_at = time.time()
    logger.info(f"{DAEMON_NAME} starting (pid={os.getpid()})")

    try:
        cfg = config.load_config()
    except config.ConfigError as exc:
        logger.error(str(exc))
        status_tracker.record_error(str(exc))
        logger.close()
        return 1

    if args.test:
        try:
            return _send_test(cfg, logger, status_tracker)
        finally:
            logger.close()

    logger.info(
        f"Configured for ntfy server {cfg['server']} (topic masked), stale after "
        f"{cfg['stale_minutes']} min, remind every {cfg['remind_hours']} h, check every "
        f"{cfg['check_interval_seconds']} s, watching {DATA_FILE_PATH}; NWS alerts "
        + (f"every {cfg['nws_check_minutes']} min" if cfg["nws_alerts"] else "off")
    )
    _install_signal_handlers()
    state = _read_state()
    nws_state = _read_state(_nws_state_path()) if cfg["nws_alerts"] else {}
    #: Epoch seconds of the last NWS check; 0 = check on the first pass.
    last_nws_check = 0.0
    try:
        while True:
            state = _run_one_check(cfg, logger, status_tracker, state, started_at)
            if cfg["nws_alerts"] and time.time() - last_nws_check >= cfg["nws_check_minutes"] * 60:
                last_nws_check = time.time()
                nws_state = _run_nws_check(cfg, logger, status_tracker, nws_state)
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
