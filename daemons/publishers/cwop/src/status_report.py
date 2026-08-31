#!/usr/bin/env python3
"""Prints a human-readable status report for the SenseCAP CWOP Publisher
daemon.

Mirrors ``daemons/poller/src/status_report.py`` and
``daemons/publishers/weather_underground/src/status_report.py`` exactly
(same "read the persisted status file directly, don't talk to the running
process" approach — see the poller's docstring for why), just pointed at
this daemon's own ``DAEMON_NAME``/``status_dir()``.

Usage:
    python3 status_report.py
"""
import os
import sys

_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
_INCLUDE_SRC_DIR = os.path.normpath(os.path.join(_SRC_DIR, "..", "..", "..", "include", "src"))
sys.path.insert(0, _SRC_DIR)
sys.path.insert(0, _INCLUDE_SRC_DIR)

import config  # noqa: E402  (for config_path())
import daemon_logging  # noqa: E402  (for active_log_path())
import daemon_status  # noqa: E402
import publisher  # noqa: E402  (for DAEMON_NAME, log_dir() and status_dir())


def daemon_paths():
    """Returns the daemon's on-disk locations, for the status report.

    Every path is resolved the same way the daemon itself resolves it at
    run time — via ``config.config_path()`` and ``publisher.log_dir()``,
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
        "Executable": os.path.abspath(publisher.__file__),
        "Log file": daemon_logging.active_log_path(publisher.DAEMON_NAME, publisher.log_dir()),
        "Config file": config.config_path(),
    }


def main():
    """Loads and prints this daemon's status report.

    Returns:
        int: 0 if a status file was found and printed, 1 if no status has
        ever been recorded.
    """
    status_path = os.path.join(publisher.status_dir(), f"{publisher.DAEMON_NAME}.status.json")
    state = daemon_status.load_status(status_path)
    print(daemon_status.format_report(publisher.DAEMON_NAME, state, paths=daemon_paths()))
    return 0 if state is not None else 1


if __name__ == "__main__":
    sys.exit(main())
