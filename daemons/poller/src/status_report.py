#!/usr/bin/env python3
"""Prints a human-readable status report for the SenseCAP Poller daemon.

Deliberately reads the persisted status file directly (via
``daemon_status.load_status``) rather than talking to the running daemon
process — this is what lets ``poller-status.sh`` report something useful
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

import daemon_status  # noqa: E402
import poller  # noqa: E402  (for DAEMON_NAME/STATUS_DIR constants)


def main():
    """Loads and prints the poller's status report.

    Returns:
        int: 0 if a status file was found and printed, 1 if no status has
        ever been recorded (still prints an explanatory message either
        way — 1 just lets a caller/monitoring script distinguish the two
        cases without parsing the text).
    """
    status_path = os.path.join(poller.STATUS_DIR, f"{poller.DAEMON_NAME}.status.json")
    state = daemon_status.load_status(status_path)
    print(daemon_status.format_report(poller.DAEMON_NAME, state))
    return 0 if state is not None else 1


if __name__ == "__main__":
    sys.exit(main())
