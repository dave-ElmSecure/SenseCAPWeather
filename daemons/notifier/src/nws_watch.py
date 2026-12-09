#!/usr/bin/env python3
"""National Weather Service alerts for the SenseCAP ntfy Notifier: fetches
the alerts in force at the station's position and works out which ntfy
notifications that calls for.

The same NWS endpoint and normalization rules as the dashboards
(``apache/cgi-bin/_nws_alerts.py``, ``NWSAlert.swift``, ``NWSAlert.cs``):
``GET https://api.weather.gov/alerts/active?point=<lat>,<lon>&status=actual``;
cancellations, alerts with no event name, and alerts already past their end
are dropped; repeats of the same event and headline are kept once. Those
rules are duplicated here, not shared, because each daemon is deployed on
its own (see daemons/README.md).

What has been announced is a dict of NWS alert ids, kept by ``notifier.py``
in ``<status dir>/sensecap-notifier.nws.json``::

    {"sent": {"<alert id>": {"event": "Wind Advisory", "ends": 1765260000.0}}}

Each check:

* an alert whose id isn't in ``sent`` is announced, unless it is an NWS
  update of one already announced (its ``references`` name an id in
  ``sent``): then it silently takes that one's place, so an extended or
  re-worded warning doesn't arrive twice;
* an id in ``sent`` that is no longer in force is announced as ended (if
  ``ended_notices`` is on) and forgotten.

Everything except :func:`fetch` is a pure function, unit-testable with a
fixed "now".
"""
import json
import time
from datetime import datetime
import urllib.parse
import urllib.request

import http_client

#: Base URL of the National Weather Service API.
API_ROOT = "https://api.weather.gov"

#: Identifies this daemon to NWS, which asks every client for a
#: User-Agent naming the application.
USER_AGENT = "SenseCAP_WeatherNotifier/1.0 (self-hosted personal weather station)"

#: CAP severities, most to least severe. Anything else ranks as "Unknown".
SEVERITY_ORDER = ("Extreme", "Severe", "Moderate", "Minor", "Unknown")

#: ntfy priority for a new alert, by severity: an Extreme warning (e.g. a
#: Tornado Warning) breaks through Do Not Disturb on phones that allow it,
#: a Severe one sounds/vibrates, and the rest arrive quietly.
SEVERITY_PRIORITY = {"Extreme": "max", "Severe": "high", "Moderate": "default", "Minor": "low", "Unknown": "low"}

#: ntfy tags (shown as emoji by the ntfy apps) for a new alert, by severity.
SEVERITY_TAGS = {"Extreme": "rotating_light", "Severe": "warning", "Moderate": "warning",
                 "Minor": "information_source", "Unknown": "information_source"}

#: ntfy priority and tag for an "alert ended" notice.
ENDED_PRIORITY = "low"
ENDED_TAG = "white_check_mark"

#: Longest notification body sent, in characters. ntfy accepts 4096 bytes
#: before turning a message into an attachment; this leaves room for
#: multi-byte characters.
MAX_MESSAGE_CHARS = 1500


class FetchError(Exception):
    """Raised when NWS couldn't be asked, or answered with an error.

    ``notifier.py`` logs it and leaves the announced alerts untouched, so
    nothing is wrongly announced as ended, and asks again next time.
    """


def alerts_url(latitude, longitude):
    """Builds the /alerts/active URL for a point.

    Args:
        latitude (float): Decimal degrees.
        longitude (float): Decimal degrees.

    Returns:
        str: The URL, the point rounded to 4 decimal places (the most NWS accepts).
    """
    point = f"{round(latitude, 4)},{round(longitude, 4)}"
    return f"{API_ROOT}/alerts/active?" + urllib.parse.urlencode({"point": point, "status": "actual"})


def reflow(text):
    """Joins NWS's hard-wrapped lines into paragraphs — the same algorithm as
    ``_nws_alerts.py``'s ``reflow()``.

    Args:
        text (str | None): NWS description/instruction text.

    Returns:
        str: Paragraphs separated by one blank line, each a single line
        with whitespace runs collapsed; "" for None/blank.
    """
    if not text:
        return ""
    paragraphs, current = [], []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = " ".join(line.split())
        if line:
            current.append(line)
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return "\n\n".join(paragraphs)


def parse_time(value):
    """Parses an NWS ISO-8601 time.

    Args:
        value (str | None): e.g. ``"2026-12-08T14:00:00-08:00"``.

    Returns:
        float | None: Epoch seconds, or None if missing or unparseable.
    """
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.timestamp() if moment.tzinfo else None


def normalize(geojson, now):
    """Reduces an /alerts/active response to the alerts in force.

    Args:
        geojson (object): The parsed response body.
        now (float): Current epoch seconds, for dropping ended alerts.

    Returns:
        list[dict]: Most severe first, then earliest start (no start last).
        Each has ``id`` (str), ``event`` (str, non-empty), ``headline``,
        ``severity`` (one of :data:`SEVERITY_ORDER`), ``ends`` (epoch
        seconds or None), ``area``, ``description``, ``instruction``
        (str; text re-flowed) and ``references`` (list of alert ids this
        one updates). Anything malformed is skipped; a body that isn't a
        FeatureCollection gives [].
    """
    features = geojson.get("features") if isinstance(geojson, dict) else None
    if not isinstance(features, list):
        return []
    result, seen = [], set()
    for feature in features:
        props = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(props, dict) or props.get("messageType") == "Cancel":
            continue
        event = str(props.get("event") or "").strip()
        if not event:
            continue
        ends = parse_time(props.get("ends")) or parse_time(props.get("expires"))
        if ends is not None and ends <= now:
            continue
        headline = str(props.get("headline") or "").strip()
        if (event, headline) in seen:
            continue
        seen.add((event, headline))
        severity = props.get("severity") if props.get("severity") in SEVERITY_ORDER else "Unknown"
        references = [ref.get("identifier") for ref in props.get("references") or []
                      if isinstance(ref, dict) and isinstance(ref.get("identifier"), str)]
        result.append({
            "id": str(props.get("id") or feature.get("id") or f"{event}|{headline}"),
            "event": event,
            "headline": headline,
            "severity": severity,
            "starts": parse_time(props.get("onset")) or parse_time(props.get("effective")),
            "ends": ends,
            "area": str(props.get("areaDesc") or "").strip(),
            "description": reflow(props.get("description")),
            "instruction": reflow(props.get("instruction")),
            "references": references,
        })
    result.sort(key=lambda a: (SEVERITY_ORDER.index(a["severity"]),
                               a["starts"] if a["starts"] is not None else float("inf")))
    return result


def fetch(cfg, logger, status_tracker, now=None):
    """Fetches the alerts in force at the configured position.

    Args:
        cfg (dict): As returned by ``config.load_config()`` — uses
            ``nws_latitude``/``nws_longitude``.
        logger (daemon_logging.DailyRotatingLogger): For the request's log line.
        status_tracker (daemon_status.StatusTracker): Counts the request.
        now (float | None): Current epoch seconds; None = ``time.time()``.

    Returns:
        list[dict]: As :func:`normalize`. A point outside NWS coverage (NWS
        answers HTTP 400) gives [], since NWS can't warn about it.

    Raises:
        FetchError: If the request failed, NWS answered another non-200
            status, or the body wasn't JSON.
    """
    request = urllib.request.Request(
        alerts_url(cfg["nws_latitude"], cfg["nws_longitude"]),
        headers={"User-Agent": USER_AGENT, "Accept": "application/geo+json"},
    )
    try:
        status, body = http_client.logged_request(
            request, description="NWS alerts", logger=logger, status_tracker=status_tracker)
    except http_client.RequestFailed as exc:
        raise FetchError(str(exc)) from exc
    if status == 400:
        return []
    if status != 200:
        raise FetchError(f"NWS returned HTTP {status}")
    try:
        geojson = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise FetchError(f"NWS returned a body that isn't JSON: {exc}") from exc
    return normalize(geojson, time.time() if now is None else now)


def _format_time(epoch_seconds):
    """Formats a time as host-local "Tue Dec 8 22:00".

    Args:
        epoch_seconds (float): The moment.

    Returns:
        str: Weekday, month, day and 24-hour time.
    """
    moment = time.localtime(epoch_seconds)
    return time.strftime("%a %b ", moment) + str(moment.tm_mday) + time.strftime(" %H:%M", moment)


def _truncate(text, limit=MAX_MESSAGE_CHARS):
    """Cuts `text` to at most `limit` characters, ending in "…" if cut.

    Args:
        text (str): The text.
        limit (int): Maximum length, > 1.

    Returns:
        str: `text`, or its first `limit - 1` characters plus "…".
    """
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def new_alert_note(alert):
    """The notification announcing one alert.

    Args:
        alert (dict): As :func:`normalize` returns.

    Returns:
        dict: ``kind`` ("new"), ``id``, ``title``, ``message``, ``tags``,
        ``priority``, ``alert``.
    """
    lines = [alert["headline"] or alert["event"]]
    if alert["ends"] is not None:
        lines.append(f"Until {_format_time(alert['ends'])}.")
    if alert["area"]:
        lines.append(f"Area: {alert['area']}")
    if alert["instruction"]:
        lines += ["", alert["instruction"]]
    elif alert["description"]:
        lines += ["", alert["description"]]
    return {
        "kind": "new",
        "id": alert["id"],
        "title": f"NWS: {alert['event']}",
        "message": _truncate("\n".join(lines)),
        "tags": SEVERITY_TAGS[alert["severity"]],
        "priority": SEVERITY_PRIORITY[alert["severity"]],
        "alert": alert,
    }


def ended_note(alert_id, entry):
    """The notification saying an announced alert is no longer in force.

    Args:
        alert_id (str): The alert's id.
        entry (dict): Its ``sent`` entry (``event``, ``ends``).

    Returns:
        dict: ``kind`` ("ended"), ``id``, ``title``, ``message``, ``tags``, ``priority``.
    """
    return {
        "kind": "ended",
        "id": alert_id,
        "title": f"NWS: {entry.get('event', 'Alert')} ended",
        "message": f"The National Weather Service {entry.get('event', 'alert')} for the station's area "
                   "has ended or been cancelled.",
        "tags": ENDED_TAG,
        "priority": ENDED_PRIORITY,
    }


def plan(state, alerts, ended_notices):
    """Works out what to send and how the state changes, given the alerts now in force.

    Args:
        state (dict): ``{"sent": {id: {"event", "ends"}}}`` from the last
            check (missing keys are treated as empty).
        alerts (list[dict]): As :func:`normalize` returns.
        ended_notices (bool): Whether to announce alerts that have ended.

    Returns:
        tuple[list[dict], dict]: The notifications to send (new alerts
        first, most severe first, then ended ones), and the state after
        silently carrying over updates of already-announced alerts. Apply
        each successfully sent note with :func:`record_sent`.
    """
    sent = dict(state.get("sent") or {})
    notes = []
    current_ids = set()
    for alert in alerts:
        current_ids.add(alert["id"])
        if alert["id"] in sent:
            continue
        replaced = [ref for ref in alert["references"] if ref in sent]
        if replaced:
            # An NWS update of an alert already announced: take its place quietly.
            for ref in replaced:
                sent.pop(ref)
            sent[alert["id"]] = {"event": alert["event"], "ends": alert["ends"]}
            continue
        notes.append(new_alert_note(alert))
    for alert_id in sorted(sent):
        if alert_id in current_ids:
            continue
        if ended_notices:
            notes.append(ended_note(alert_id, sent[alert_id]))
        else:
            sent.pop(alert_id)
    return notes, {"sent": sent}


def record_sent(state, note):
    """Updates the state for a notification that was delivered.

    Args:
        state (dict): The state from :func:`plan`; modified in place.
        note (dict): A note from :func:`plan` that ntfy accepted.
    """
    sent = state.setdefault("sent", {})
    if note["kind"] == "new":
        sent[note["id"]] = {"event": note["alert"]["event"], "ends": note["alert"]["ends"]}
    else:
        sent.pop(note["id"], None)
