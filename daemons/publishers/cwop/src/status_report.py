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

import daemon_status  # noqa: E402
import publisher  # noqa: E402  (for DAEMON_NAME and status_dir())


def main():
    """Loads and prints this daemon's status report.

    Returns:
        int: 0 if a status file was found and printed, 1 if no status has
        ever been recorded.
    """
    status_path = os.path.join(publisher.status_dir(), f"{publisher.DAEMON_NAME}.status.json")
    state = daemon_status.load_status(status_path)
    print(daemon_status.format_report(publisher.DAEMON_NAME, state))
    return 0 if state is not None else 1


if __name__ == "__main__":
    sys.exit(main())
