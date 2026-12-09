#!/usr/bin/env python3
"""Prints a one-screen summary of the SenseCAP poller and every installed
publisher daemon.

The poller and each publisher already have their own status script
(``poller-status.sh``, ``*-publisher-status.sh``) that prints a long,
detailed report (``systemctl status`` plus that daemon's recorded metrics).
This script answers the broader question "is my pipeline all working?" in
one table: one row for the poller, then one per publisher, built from the
same sources:

* ``systemctl is-active`` / ``is-enabled`` for the service itself.
* ``<status dir>/<daemon>.status.json``, written by
  ``daemon_status.StatusTracker`` (request counts, last success/failure,
  last error). The poller and the publishers all write one.
* For the poller's "newest reading": the ``timestamp_ms`` of the reading it
  last wrote into ``/var/tmp/SenseCAP.data``.
* For each publisher's "newest reading": its
  ``<status dir>/<daemon>.published.json`` "last published" marker (the
  timestamp of the newest reading it has sent).

Both "newest reading" values are the reading's own observation time, so a
publisher lagging behind the poller shows up as an older value in that
column than the poller's row.

A daemon counts as *installed* when its systemd unit file exists under
``/etc/systemd/system`` (the path every ``install.sh`` writes and its
``uninstall.sh`` removes). Daemons that aren't installed are skipped unless
``--all`` is given.

Like the per-daemon status scripts, it only reads world-readable files and
asks systemd for state, so it needs no sudo, and the recorded half still
works when a service is stopped or has crashed.

Usage:
    python3 daemons_status.py [--all]

Exit status:
    0 when the poller and every installed publisher are running and their
    most recent requests succeeded; 1 when any is stopped, failing or has
    no data yet; 2 when neither the poller nor any publisher is installed.
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
#: The shared daemon code. ``daemons/`` is deployed to the host as a whole
#: (``install.sh`` rsyncs it to ``/opt/sensecap-weather/daemons``), so this
#: relative path holds both in a repo checkout and on an installed host.
_INCLUDE_SRC_DIR = os.path.normpath(os.path.join(_SCRIPT_DIR, "..", "include", "src"))
sys.path.insert(0, _INCLUDE_SRC_DIR)

import daemon_status  # noqa: E402

#: The poller daemon (``daemons/poller/``), shown as the table's first row.
#: Same shape as each :data:`PUBLISHERS` entry: ``(label, daemon name,
#: status-directory environment variable)``. ``sensecap-poller`` is
#: ``poller.DAEMON_NAME``, and ``SENSECAP_POLLER_STATUS_DIR`` is the
#: override ``poller.status_dir()`` honours.
POLLER = ("Poller", "sensecap-poller", "SENSECAP_POLLER_STATUS_DIR")

#: Every publisher daemon in ``daemons/publishers/``, in display order.
#: Each entry is ``(label, daemon name, status-directory environment
#: variable)``:
#:
#: * label: short human-readable name for the table's first column.
#: * daemon name: the publisher's ``DAEMON_NAME``, which is also its systemd
#:   unit name and the stem of its status and marker files.
#: * status-directory environment variable: the
#:   ``SENSECAP_<prefix>_PUBLISHER_STATUS_DIR`` override the publisher
#:   honours for where it keeps those files.
#:
#: A new publisher needs a line added here to show up in the summary.
PUBLISHERS = (
    ("Weather Underground", "sensecap-wu-publisher", "SENSECAP_WU_PUBLISHER_STATUS_DIR"),
    ("CWOP", "sensecap-cwop-publisher", "SENSECAP_CWOP_PUBLISHER_STATUS_DIR"),
    ("PWSWeather", "sensecap-pwsweather-publisher", "SENSECAP_PWSWEATHER_PUBLISHER_STATUS_DIR"),
    ("Windy", "sensecap-windy-publisher", "SENSECAP_WINDY_PUBLISHER_STATUS_DIR"),
    ("Weathercloud", "sensecap-weathercloud-publisher", "SENSECAP_WEATHERCLOUD_PUBLISHER_STATUS_DIR"),
    ("OpenWeatherMap", "sensecap-owm-publisher", "SENSECAP_OWM_PUBLISHER_STATUS_DIR"),
    ("AWEKAS", "sensecap-awekas-publisher", "SENSECAP_AWEKAS_PUBLISHER_STATUS_DIR"),
    ("MQTT / Home Assistant", "sensecap-mqtt-publisher", "SENSECAP_MQTT_PUBLISHER_STATUS_DIR"),
)

#: Where the installers write systemd unit files; a unit file here is what
#: marks a daemon as installed.
SYSTEMD_UNIT_DIR = "/etc/systemd/system"

#: Default directory for the status and marker files, matching the
#: poller's and each publisher's ``DEFAULT_STATUS_DIR``.
DEFAULT_STATUS_DIR = "/var/tmp"

#: The poller's output file that every publisher watches; the poller row's
#: newest reading is read from it. Fixed, not configurable, the same as in
#: the poller and publishers themselves.
DATA_FILE_PATH = "/var/tmp/SenseCAP.data"

#: Longest last-error detail shown in the table's footnotes, in characters;
#: anything longer is cut with an ellipsis. The full text is in each
#: daemon's own status report.
MAX_ERROR_LENGTH = 160


def status_dir(env_var):
    """Returns the directory a daemon keeps its status files in.

    Args:
        env_var (str): The daemon's status-directory environment variable,
            from :data:`POLLER` or :data:`PUBLISHERS`.

    Returns:
        str: ``$<env_var>`` when set and non-empty, otherwise
        :data:`DEFAULT_STATUS_DIR`; the same rule the daemon itself applies.
    """
    return os.environ.get(env_var) or DEFAULT_STATUS_DIR


def is_installed(daemon_name):
    """Reports whether a daemon's systemd unit is installed.

    Args:
        daemon_name (str): The daemon/unit name.

    Returns:
        bool: True when ``/etc/systemd/system/<daemon_name>.service`` exists.
    """
    return os.path.exists(os.path.join(SYSTEMD_UNIT_DIR, f"{daemon_name}.service"))


def systemctl_state(verb, daemon_name):
    """Asks systemd for one piece of a service's state.

    Args:
        verb (str): ``"is-active"`` or ``"is-enabled"``.
        daemon_name (str): The unit name, without ``.service``.

    Returns:
        str: systemctl's one-word answer (for example ``active``,
        ``inactive``, ``failed``, ``enabled``, ``disabled``), or ``"n/a"``
        when systemctl isn't available on this host or gives no answer.
        systemctl exits non-zero for any state other than active/enabled,
        so its exit status is deliberately ignored and only its output used.
    """
    if shutil.which("systemctl") is None:
        return "n/a"
    try:
        result = subprocess.run(
            ["systemctl", verb, f"{daemon_name}.service"],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "n/a"
    return result.stdout.strip().splitlines()[0] if result.stdout.strip() else "n/a"


def last_published_time(daemon_name, directory):
    """Reads a publisher's "last published" marker.

    Args:
        daemon_name (str): The publisher's daemon name.
        directory (str): Its status directory.

    Returns:
        datetime.datetime | None: The local-time timestamp of the newest
        reading the publisher has successfully sent, or ``None`` if it
        hasn't published anything yet or the marker can't be read.
    """
    path = os.path.join(directory, f"{daemon_name}.published.json")
    try:
        with open(path, encoding="utf-8") as handle:
            timestamp_ms = int(json.load(handle)["last_published_timestamp_ms"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return datetime.datetime.fromtimestamp(timestamp_ms / 1000).astimezone()


def last_written_time():
    """Reads the timestamp of the reading the poller last wrote.

    Returns:
        datetime.datetime | None: The local-time observation timestamp
        (the file's ``timestamp_ms`` field) of the reading currently in
        :data:`DATA_FILE_PATH`, or ``None`` if the file doesn't exist or
        can't be parsed (the same fallback the poller's own
        ``_read_last_written_timestamp_ms`` uses).
    """
    try:
        with open(DATA_FILE_PATH, encoding="utf-8") as handle:
            timestamp_ms = int(json.load(handle)["timestamp_ms"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return datetime.datetime.fromtimestamp(timestamp_ms / 1000).astimezone()


def age(moment, now):
    """Formats how long ago something happened.

    Args:
        moment (datetime.datetime | None): The event's time, timezone-aware.
        now (datetime.datetime): The current time, timezone-aware.

    Returns:
        str: For example ``"00:04:12 ago"`` or ``"2d 03:00:00 ago"``, using
        the same duration format as the per-daemon status reports, or
        ``"never"`` when ``moment`` is ``None``.
    """
    if moment is None:
        return "never"
    # _format_timedelta is daemon_status's own formatter; reusing it keeps
    # this summary's durations identical to the detailed reports'.
    return f"{daemon_status._format_timedelta(now - moment)} ago"


def health(active_state, state):
    """Condenses a daemon's state into one verdict word.

    Args:
        active_state (str): ``systemctl is-active``'s answer.
        state (dict | None): The daemon's recorded status, as returned
            by ``daemon_status.load_status``.

    Returns:
        str: One of:

        * ``"STOPPED"``: the service isn't active (systemd is available
          but reports anything other than ``active``).
        * ``"NO DATA"``: no status has been recorded, or the daemon hasn't
          made a request yet.
        * ``"FAILING"``: its most recent request failed (the last failure is
          newer than the last success, or there has never been a success).
        * ``"OK"``: its most recent request succeeded.
    """
    if active_state not in ("active", "n/a"):
        return "STOPPED"
    if state is None or not state.get("requests_total"):
        return "NO DATA"
    last_success = daemon_status._parse_iso(state.get("last_success_time"))
    last_failure = daemon_status._parse_iso(state.get("last_failure_time"))
    if last_failure is not None and (last_success is None or last_failure > last_success):
        return "FAILING"
    return "OK"


def summarize(label, daemon_name, env_var, now, is_poller=False):
    """Collects one daemon's row of the summary.

    Args:
        label (str): Display name.
        daemon_name (str): Daemon/unit name.
        env_var (str): Status-directory environment variable.
        now (datetime.datetime): The current time, timezone-aware.
        is_poller (bool): True for the poller's row, whose newest reading
            comes from :func:`last_written_time` instead of a publisher's
            "last published" marker.

    Returns:
        dict: Keys ``label``, ``health``, ``service`` (``active/enabled``
        style; ``"not installed"`` when the unit file is missing, which
        only happens with ``--all``; ``"n/a"`` without systemd),
        ``reading`` (age of the newest reading the poller wrote or the
        publisher sent), ``success`` and ``failure`` (age of the last
        successful/failed request), ``requests`` (``succeeded/total``), and
        ``error`` (the last error's detail and time, or ``None``).
    """
    directory = status_dir(env_var)
    state = daemon_status.load_status(os.path.join(directory, f"{daemon_name}.status.json"))
    active_state = systemctl_state("is-active", daemon_name)
    enabled_state = systemctl_state("is-enabled", daemon_name)
    recorded = state or {}
    if not is_installed(daemon_name):
        service = "not installed"
    elif active_state == enabled_state == "n/a":
        service = "n/a"
    else:
        service = f"{active_state}/{enabled_state}"

    error = None
    if recorded.get("last_error_detail"):
        detail = recorded["last_error_detail"]
        if len(detail) > MAX_ERROR_LENGTH:
            detail = detail[: MAX_ERROR_LENGTH - 1] + "…"
        error = f"{detail} ({age(daemon_status._parse_iso(recorded.get('last_error_time')), now)})"

    return {
        "label": label,
        "health": health(active_state, state),
        "service": service,
        "reading": age(last_written_time() if is_poller else last_published_time(daemon_name, directory), now),
        "success": age(daemon_status._parse_iso(recorded.get("last_success_time")), now),
        "failure": age(daemon_status._parse_iso(recorded.get("last_failure_time")), now),
        "requests": f"{recorded.get('requests_succeeded', 0)}/{recorded.get('requests_total', 0)}",
        "error": error,
    }


def format_table(rows):
    """Lays the rows out as a fixed-width text table.

    Args:
        rows (list[dict]): Rows from :func:`summarize`; the poller's row,
            when present, is first and flagged with ``is_poller``.

    Returns:
        str: A header line, a rule, and one line per row, each column
        padded to its widest value, with another rule between the
        poller's row and the publishers'.
    """
    columns = (
        ("Daemon", "label"),
        ("Health", "health"),
        ("Service", "service"),
        ("Newest reading", "reading"),
        ("Last success", "success"),
        ("Last failure", "failure"),
        ("OK/requests", "requests"),
    )
    widths = [max(len(title), *(len(row[key]) for row in rows)) for title, key in columns]
    lines = ["  ".join(title.ljust(width) for (title, _), width in zip(columns, widths)).rstrip()]
    rule = "  ".join("-" * width for width in widths)
    lines.append(rule)
    for index, row in enumerate(rows):
        # A second rule separates the poller's row (always first when
        # present) from the publishers that consume its output.
        if index == 1 and rows[0].get("is_poller"):
            lines.append(rule)
        lines.append("  ".join(row[key].ljust(width) for (_, key), width in zip(columns, widths)).rstrip())
    return "\n".join(lines)


def main(argv=None):
    """Prints the summary.

    Args:
        argv (list[str] | None): Command-line arguments, without the program
            name; ``None`` means ``sys.argv[1:]``.

    Returns:
        int: The exit status described in the module docstring.
    """
    parser = argparse.ArgumentParser(
        description="Summarize the status of the SenseCAP poller and every installed publisher daemon."
    )
    parser.add_argument("--all", action="store_true", help="also list daemons that aren't installed")
    args = parser.parse_args(argv)

    now = datetime.datetime.now().astimezone()
    print(f"SenseCAP poller and publishers, {now:%Y-%m-%d %H:%M:%S %Z}")
    print()

    rows = []
    if args.all or is_installed(POLLER[1]):
        rows.append(dict(summarize(*POLLER, now, is_poller=True), is_poller=True))
    rows.extend(
        summarize(label, name, env_var, now)
        for label, name, env_var in PUBLISHERS
        if args.all or is_installed(name)
    )
    if not rows:
        print("Neither the poller nor any publisher daemon is installed. (Use --all to list them anyway.)")
        return 2

    print(format_table(rows))

    errors = [row for row in rows if row["error"]]
    if errors:
        print("\nLast errors:")
        for row in errors:
            print(f"  {row['label']}: {row['error']}")

    print("\nDetail for one daemon: bash daemons/poller/scripts/poller-status.sh")
    print("                   or: bash daemons/publishers/<name>/scripts/<name>-publisher-status.sh")
    return 0 if all(row["health"] == "OK" for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
