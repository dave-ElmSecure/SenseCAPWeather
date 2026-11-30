#!/usr/bin/env python3
"""Prints a human-readable status report for the SenseCAP Notifier daemon.

Deliberately reads the persisted status file directly (via
``daemon_status.load_status``) rather than talking to the running daemon
process — this is what lets ``notifier-status.sh`` report something useful
(e.g. "last started 3 days ago, no successful poll since") even if the
daemon has crashed or isn't running at all.

Usage:
    python3 status_report.py
"""
import os
import sys

_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
_INCLUDE_SRC_DIR = os.path.normpath(os.path.join(_SRC_DIR, "..", "..", "include", "src"))
sys.path.insert(0, _SRC_DIR)
sys.path.insert(0, _INCLUDE_SRC_DIR)

import config  # noqa: E402  (for config_path())
import daemon_logging  # noqa: E402  (for active_log_path())
import daemon_status  # noqa: E402
import notifier  # noqa: E402  (for DAEMON_NAME, log_dir() and status_dir())


def daemon_paths():
    """Returns the daemon's on-disk locations, for the status report.

    Every path is resolved the same way the daemon itself resolves it at
    run time — via ``config.config_path()`` and ``notifier.log_dir()``,
    both of which honour this daemon's environment-variable overrides —
    so a report run against a non-default config or log directory names
    the files actually in use, not the installed defaults.

    Returns:
        dict[str, str]: Ordered label-to-path mapping of the executable,
        the active log file, and the .ini config file, ready to hand to
        ``daemon_status.format_report(..., paths=...)``. Paths are
        reported whether or not the files currently exist — a daemon that
        has never run still has a well-defined log path, and a missing
        .ini is itself worth seeing named in the report.
    """
    return {
        "Executable": os.path.abspath(notifier.__file__),
        "Log file": daemon_logging.active_log_path(notifier.DAEMON_NAME, notifier.log_dir()),
        "Config file": config.config_path(),
    }


def main():
    """Loads and prints the notifier's status report.

    Returns:
        int: 0 if a status file was found and printed, 1 if no status has
        ever been recorded (still prints an explanatory message either
        way — 1 just lets a caller/monitoring script distinguish the two
        cases without parsing the text).
    """
    status_path = os.path.join(notifier.status_dir(), f"{notifier.DAEMON_NAME}.status.json")
    state = daemon_status.load_status(status_path)
    print(daemon_status.format_report(notifier.DAEMON_NAME, state, paths=daemon_paths()))
    return 0 if state is not None else 1


if __name__ == "__main__":
    sys.exit(main())
