#!/usr/bin/env python3
"""Alert rules for the SenseCAP ntfy Notifier: which problems are active
right now, and which notifications that calls for.

Pure functions over plain dicts, with no file or network access, so every
rule is unit-testable with a fixed "now". ``notifier.py`` reads the data
file, calls :func:`evaluate` and :func:`plan`, sends what :func:`plan`
returns, and persists the state it hands back.

Three conditions are watched:

* ``stale`` — no new reading for ``stale_minutes``. The reading's own
  ``timestamp_ms`` is what's aged, so this catches a dead station, a
  SenseCAP outage and a stopped poller alike. With no data file at all,
  the age is counted from when this daemon started instead.
* ``offline`` — SenseCAP's own ``online`` flag in the data file's
  ``station_status`` (see ``daemons/poller/README.md``) is false.
* ``battery_low`` — that ``station_status`` says the battery is low.

``offline``/``battery_low`` come from the data file, which the poller only
rewrites when a new reading arrives. They therefore describe the station
as of its last reading. A station that goes quiet is reported by
``stale``, not by these two.
"""
import time

#: Every condition this module knows, in the order notifications for them
#: are sent when several change in one check.
CONDITIONS = ("stale", "offline", "battery_low")

#: ntfy tags (rendered as emoji by the ntfy apps —
#: https://docs.ntfy.sh/emojis/) for an alert/reminder and for a recovery.
_ALERT_TAGS = {"stale": "warning", "offline": "warning", "battery_low": "battery"}
_RECOVERY_TAG = "white_check_mark"


def _format_clock(epoch_seconds):
    """Formats a time as local "HH:MM", or "Mon DD HH:MM" if not today.

    Args:
        epoch_seconds (float): The moment to format.

    Returns:
        str: e.g. ``"14:05"`` or ``"Nov 28 14:05"`` (host local time).
    """
    moment = time.localtime(epoch_seconds)
    if time.strftime("%Y%m%d", moment) == time.strftime("%Y%m%d", time.localtime()):
        return time.strftime("%H:%M", moment)
    return time.strftime("%b %d %H:%M", moment)


def format_duration(seconds):
    """Formats a span as e.g. "52 min", "3 h 5 min" or "2 d 4 h".

    Args:
        seconds (float): Length of the span, >= 0 (negative is treated as 0).

    Returns:
        str: The span rounded down to whole minutes, at most two units.
    """
    minutes = int(max(0, seconds) // 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days} d {hours} h" if hours else f"{days} d"
    if hours:
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"
    return f"{minutes} min"


def evaluate(envelope, cfg, now, started_at):
    """Works out which conditions are active right now.

    Args:
        envelope (dict | None): The parsed data file (``timestamp_ms``,
            optional ``station_status``), or ``None`` if it's missing or
            unreadable.
        cfg (dict): As returned by ``config.load_config()`` — uses
            ``stale_minutes``, ``battery_alerts``, ``offline_alerts``.
        now (float): Current epoch seconds.
        started_at (float): Epoch seconds this daemon started; the "last
            heard from" time while there's no data file at all.

    Returns:
        dict[str, dict]: For each condition in :data:`CONDITIONS` that's
        enabled, ``{"active": bool, "detail": str}``; ``detail`` is the
        human-readable body of an alert for it. Disabled conditions are
        left out, which :func:`plan` treats as inactive.
    """
    stale_seconds = cfg["stale_minutes"] * 60
    result = {}

    if envelope is None:
        age = now - started_at
        result["stale"] = {
            "active": age >= stale_seconds,
            "detail": f"No reading available from the SenseCAP Poller for {format_duration(age)} "
                      "(/var/tmp/SenseCAP.data is missing or unreadable).",
        }
        return result

    reading_at = envelope["timestamp_ms"] / 1000
    age = now - reading_at
    result["stale"] = {
        "active": age >= stale_seconds,
        "detail": f"No new reading since {_format_clock(reading_at)} ({format_duration(age)} ago).",
    }

    status = envelope.get("station_status")
    if not isinstance(status, dict):
        return result
    if cfg["offline_alerts"] and "online" in status:
        result["offline"] = {
            "active": status.get("online") is False,
            "detail": "SenseCAP reports the weather station offline.",
        }
    if cfg["battery_alerts"] and "battery_low" in status:
        percent = status.get("battery_percent")
        suffix = f" ({percent}%)" if isinstance(percent, int) else ""
        result["battery_low"] = {
            "active": status.get("battery_low") is True,
            "detail": f"SenseCAP reports the weather station's battery is low{suffix}.",
        }
    return result


#: Notification title per condition and kind ("alert" also covers reminders).
_TITLES = {
    ("stale", "alert"): "Weather station not reporting",
    ("stale", "recovered"): "Weather station reporting again",
    ("offline", "alert"): "Weather station offline",
    ("offline", "recovered"): "Weather station back online",
    ("battery_low", "alert"): "Weather station battery low",
    ("battery_low", "recovered"): "Weather station battery OK",
}


def plan(state, current, cfg, now):
    """Decides which notifications to send this check.

    Args:
        state (dict): Persisted per-condition state from the previous
            check: ``{condition: {"active": bool, "since": float,
            "last_notified": float | None}}``. Missing conditions are
            treated as inactive.
        current (dict): As returned by :func:`evaluate`.
        cfg (dict): Uses ``recovery_notices`` and ``remind_hours``.
        now (float): Current epoch seconds.

    Returns:
        list[dict]: Notifications to send, in :data:`CONDITIONS` order.
        Each is ``{"condition", "kind" ("alert" | "reminder" |
        "recovered"), "title", "message", "tags"}``. Sending them and
        recording the result is left to :func:`record_sent` /
        :func:`advance`, so a failed send can be retried next check.
    """
    remind_seconds = cfg["remind_hours"] * 3600
    notes = []
    for condition in CONDITIONS:
        previous = state.get(condition) or {}
        was_active = bool(previous.get("active"))
        now_entry = current.get(condition)
        is_active = bool(now_entry and now_entry["active"])
        last_notified = previous.get("last_notified")

        if is_active and (not was_active or last_notified is None):
            kind = "alert"
        elif is_active and remind_seconds and now - last_notified >= remind_seconds:
            kind = "reminder"
        elif not is_active and last_notified is not None and cfg["recovery_notices"]:
            # Covers both "cleared this check" and "cleared earlier, but
            # the recovery notice failed to send" — advance() keeps
            # last_notified on a cleared condition until it's announced.
            kind = "recovered"
        else:
            continue

        if kind == "recovered":
            lasted = format_duration(now - previous.get("since", now))
            message = f"Cleared after {lasted}."
            if condition == "stale" and now_entry:
                message = f"New reading received after {lasted} without one."
            tags = _RECOVERY_TAG
        else:
            message = now_entry["detail"]
            if kind == "reminder":
                message = f"Still happening ({format_duration(now - previous.get('since', now))}). {message}"
            tags = _ALERT_TAGS[condition]
        notes.append({
            "condition": condition,
            "kind": kind,
            "title": _TITLES[(condition, "recovered" if kind == "recovered" else "alert")],
            "message": message,
            "tags": tags,
        })
    return notes


def advance(state, current, now):
    """The new persisted state after this check, before any notification is recorded.

    Args:
        state (dict): Previous state, as :func:`plan` takes it.
        current (dict): As returned by :func:`evaluate`.
        now (float): Current epoch seconds.

    Returns:
        dict: A new state dict. A condition that just became active gets
        ``since = now`` and ``last_notified = None`` (so :func:`plan`
        alerts until a send succeeds); one that stays active keeps its
        ``since``/``last_notified``; one that cleared becomes inactive.
        A cleared condition keeps ``last_notified`` until its recovery
        notice is recorded, so a failed recovery send is retried.
    """
    new_state = {}
    for condition in CONDITIONS:
        previous = dict(state.get(condition) or {})
        entry = current.get(condition)
        is_active = bool(entry and entry["active"])
        if is_active and previous.get("active"):
            new_state[condition] = previous
        elif is_active:
            new_state[condition] = {"active": True, "since": now, "last_notified": None}
        elif previous.get("active") or previous.get("last_notified") is not None:
            new_state[condition] = {
                "active": False,
                "since": previous.get("since", now),
                "last_notified": previous.get("last_notified"),
            }
    return new_state


def record_sent(state, note, now):
    """Records that one notification from :func:`plan` was delivered.

    Args:
        state (dict): The state from :func:`advance`, updated in place.
        note (dict): The delivered notification.
        now (float): Current epoch seconds.

    Returns:
        dict: `state`. An alert/reminder sets ``last_notified = now``; a
        recovery notice drops the condition, closing it out.
    """
    if note["kind"] == "recovered":
        state.pop(note["condition"], None)
    else:
        state.setdefault(note["condition"], {"active": True, "since": now})["last_notified"] = now
    return state


def close_unannounced(state, cfg):
    """Drops cleared conditions that will never get a recovery notice.

    Args:
        state (dict): The state after this check's sends, updated in place.
        cfg (dict): Uses ``recovery_notices``.

    Returns:
        dict: `state`, without inactive entries that were never notified
        about, or every inactive entry if recovery notices are off.
    """
    for condition in list(state):
        entry = state[condition]
        if not entry.get("active") and (entry.get("last_notified") is None or not cfg["recovery_notices"]):
            del state[condition]
    return state
