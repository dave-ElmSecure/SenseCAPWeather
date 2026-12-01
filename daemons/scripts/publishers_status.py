#!/usr/bin/env python3
"""Prints a one-screen summary of every installed SenseCAP publisher daemon.

Each publisher already has its own ``*-publisher-status.sh`` that prints a
long, detailed report (``systemctl status`` plus that daemon's recorded
metrics). This script answers the broader question "are my publishers all
working?" in one table, one row per publisher, built from the same sources:

* ``systemctl is-active`` / ``is-enabled`` for the service itself.
* ``<status dir>/<daemon>.status.json``, written by
  ``daemon_status.StatusTracker`` (request counts, last success/failure,
  last error).
* ``<status dir>/<daemon>.published.json``, each publisher's "last
  published" marker (the timestamp of the newest reading it has sent).
* The modification time of the poller's ``/var/tmp/SenseCAP.data``, shown
  once at the top, so a publisher lagging behind the poller stands out.

A publisher counts as *installed* when its systemd unit file exists under
``/etc/systemd/system`` (the path every publisher's ``install.sh`` writes
and its ``uninstall.sh`` removes). Publishers that aren't installed are
skipped unless ``--all`` is given.

Like the per-daemon status scripts, it only reads world-readable files and
asks systemd for state, so it needs no sudo, and the recorded half still
works when a service is stopped or has crashed.

Usage:
    python3 publishers_status.py [--all]

Exit status:
    0 when every installed publisher is running and its most recent request
    succeeded; 1 when any is stopped or failing; 2 when no publisher is
    installed at all.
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

#: Every publisher daemon in ``daemons/publishers/``, in display order.
#: Each entry is ``(label, daemon name, environment-variable prefix)``:
#:
#: * label: short human-readable name for the table's first column.
#: * daemon name: the publisher's ``DAEMON_NAME``, which is also its systemd
#:   unit name and the stem of its status and marker files.
#: * prefix: the ``SENSECAP_<prefix>_PUBLISHER_*`` prefix its environment
#:   overrides use; only ``..._STATUS_DIR`` matters here.
#:
#: A new publisher needs a line added here to show up in the summary.
PUBLISHERS = (
    ("Weather Underground", "sensecap-wu-publisher", "WU"),
    ("CWOP", "sensecap-cwop-publisher", "CWOP"),
    ("PWSWeather", "sensecap-pwsweather-publisher", "PWSWEATHER"),
    ("Windy", "sensecap-windy-publisher", "WINDY"),
    ("Weathercloud", "sensecap-weathercloud-publisher", "WEATHERCLOUD"),
    ("OpenWeatherMap", "sensecap-owm-publisher", "OWM"),
    ("AWEKAS", "sensecap-awekas-publisher", "AWEKAS"),
)

#: Where the installers write systemd unit files; a unit file here is what
#: marks a publisher as installed.
SYSTEMD_UNIT_DIR = "/etc/systemd/system"

#: Default directory for the status and marker files, matching each
#: publisher's ``DEFAULT_STATUS_DIR``.
DEFAULT_STATUS_DIR = "/var/tmp"

#: The poller's output file that every publisher watches. Fixed, not
#: configurable, the same as in the publishers themselves.
DATA_FILE_PATH = "/var/tmp/SenseCAP.data"

#: Longest last-error detail shown in the table's footnotes, in characters;
#: anything longer is cut with an ellipsis. The full text is in each
#: publisher's own status report.
MAX_ERROR_LENGTH = 160


def status_dir(prefix):
    """Returns the directory a publisher keeps its status files in.

    Args:
        prefix (str): The publisher's environment-variable prefix, from
            :data:`PUBLISHERS`.

    Returns:
        str: ``$SENSECAP_<prefix>_PUBLISHER_STATUS_DIR`` when set and
        non-empty, otherwise :data:`DEFAULT_STATUS_DIR`; the same rule the
        publisher itself applies.
    """
    return os.environ.get(f"SENSECAP_{prefix}_PUBLISHER_STATUS_DIR") or DEFAULT_STATUS_DIR


def is_installed(daemon_name):
    """Reports whether a publisher's systemd unit is installed.

    Args:
        daemon_name (str): The publisher's daemon/unit name.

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
    """Condenses a publisher's state into one verdict word.

    Args:
        active_state (str): ``systemctl is-active``'s answer.
        state (dict | None): The publisher's recorded status, as returned
            by ``daemon_status.load_status``.

    Returns:
        str: One of:

        * ``"STOPPED"``: the service isn't active (systemd is available
          but reports anything other than ``active``).
        * ``"NO DATA"``: no status has been recorded, or the publisher
          hasn't made a request yet.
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


def summarize(label, daemon_name, prefix, now):
    """Collects one publisher's row of the summary.

    Args:
        label (str): Display name.
        daemon_name (str): Daemon/unit name.
        prefix (str): Environment-variable prefix.
        now (datetime.datetime): The current time, timezone-aware.

    Returns:
        dict: Keys ``label``, ``health``, ``service`` (``active/enabled``
        style; ``"not installed"`` when the unit file is missing, which
        only happens with ``--all``; ``"n/a"`` without systemd), ``published`` (age of the newest reading sent), ``success``
        and ``failure`` (age of the last successful/failed request),
        ``requests`` (``succeeded/total``), and ``error`` (the last error's
        detail and time, or ``None``).
    """
    directory = status_dir(prefix)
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
        "published": age(last_published_time(daemon_name, directory), now),
        "success": age(daemon_status._parse_iso(recorded.get("last_success_time")), now),
        "failure": age(daemon_status._parse_iso(recorded.get("last_failure_time")), now),
        "requests": f"{recorded.get('requests_succeeded', 0)}/{recorded.get('requests_total', 0)}",
        "error": error,
    }


def format_table(rows):
    """Lays the rows out as a fixed-width text table.

    Args:
        rows (list[dict]): Rows from :func:`summarize`.

    Returns:
        str: A header line, a rule, and one line per row, each column
        padded to its widest value.
    """
    columns = (
        ("Publisher", "label"),
        ("Health", "health"),
        ("Service", "service"),
        ("Last reading sent", "published"),
        ("Last success", "success"),
        ("Last failure", "failure"),
        ("OK/requests", "requests"),
    )
    widths = [max(len(title), *(len(row[key]) for row in rows)) for title, key in columns]
    lines = ["  ".join(title.ljust(width) for (title, _), width in zip(columns, widths)).rstrip()]
    lines.append("  ".join("-" * width for width in widths))
    for row in rows:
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
    parser = argparse.ArgumentParser(description="Summarize the status of every installed SenseCAP publisher daemon.")
    parser.add_argument("--all", action="store_true", help="also list publishers that aren't installed")
    args = parser.parse_args(argv)

    now = datetime.datetime.now().astimezone()
    print(f"SenseCAP publishers, {now:%Y-%m-%d %H:%M:%S %Z}")
    try:
        data_time = datetime.datetime.fromtimestamp(os.path.getmtime(DATA_FILE_PATH)).astimezone()
        print(f"Poller data file {DATA_FILE_PATH} last written {age(data_time, now)}")
    except OSError:
        print(f"Poller data file {DATA_FILE_PATH} not found (is the poller running?)")
    print()

    selected = [entry for entry in PUBLISHERS if args.all or is_installed(entry[1])]
    if not selected:
        print("No publisher daemons are installed. (Use --all to list them anyway.)")
        return 2

    rows = [summarize(label, name, prefix, now) for label, name, prefix in selected]
    print(format_table(rows))

    errors = [row for row in rows if row["error"]]
    if errors:
        print("\nLast errors:")
        for row in errors:
            print(f"  {row['label']}: {row['error']}")

    print("\nDetail for one publisher: bash daemons/publishers/<name>/scripts/<name>-publisher-status.sh")
    return 0 if all(row["health"] == "OK" for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
