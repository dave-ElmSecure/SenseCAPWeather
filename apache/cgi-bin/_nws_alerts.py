#!/usr/bin/env python3
"""National Weather Service active alerts (watches, warnings, advisories).

Fetches every alert NWS currently has in force for the station's position,
from https://api.weather.gov/alerts/active?point=<lat>,<lon>&status=actual,
and normalizes it into a small, display-ready shape. Like the forecast
(see _forecast.py), the position is the station's own registered SenseCAP
position (_device_position.py), and NWS coverage is US-only.

Every platform in this repo applies the same rules to the same response
(the iOS/macOS/watchOS `NWSAlertsClient.swift`, the Windows
`NwsAlertsClient.cs`, and the notifier's `nws_alerts.py`), so a given set of
NWS alerts looks the same everywhere:

    * Alerts whose ``messageType`` is ``Cancel`` are dropped (the active
      endpoint normally leaves these out, but nothing guarantees it).
    * Alerts whose end time (``ends``, else ``expires``) has already passed
      are dropped — NWS can keep serving an alert for a short while after.
    * Alerts with the same event name and headline are shown once: NWS
      sometimes returns the same alert issued for several overlapping zones.
    * The rest are sorted most severe first (Extreme, Severe, Moderate,
      Minor, Unknown), then by when they start.
    * Description and instruction text is re-flowed: NWS hard-wraps it at
      about 70 characters, so single line breaks become spaces and only
      blank-line paragraph breaks are kept.
"""
import datetime
import html
import urllib.parse
from zoneinfo import ZoneInfo

from _common import ApiError
import _i18n as i18n
from _forecast import API_ROOT, _fetch_json

#: Severity values NWS uses (CAP 1.2), most to least severe. Their position
#: here is the sort rank; anything else is ranked with "Unknown".
SEVERITY_ORDER = ("Extreme", "Severe", "Moderate", "Minor", "Unknown")

def alerts_url(lat, lon):
    """Builds the active-alerts URL for a coordinate.

    Args:
        lat: latitude, decimal degrees (-90..90).
        lon: longitude, decimal degrees (-180..180).

    Returns:
        The full URL. The coordinate is rounded to 4 decimal places (about
        11 m), the most precision NWS accepts in a point.
    """
    query = urllib.parse.urlencode({"point": f"{round(lat, 4)},{round(lon, 4)}", "status": "actual"})
    return f"{API_ROOT}/alerts/active?{query}"


def reflow(text):
    """Joins NWS's hard-wrapped lines into paragraphs.

    The same algorithm on every platform: split into lines (any of \\r\\n,
    \\r, \\n), trim each; a line that's empty after trimming ends a
    paragraph; each paragraph is its non-empty lines joined by single
    spaces, with runs of whitespace collapsed to one space; paragraphs are
    joined by one blank line.

    Args:
        text: NWS description/instruction text, or None.

    Returns:
        str: The re-flowed text; "" for None/empty/whitespace-only text.
    """
    if not text:
        return ""
    paragraphs = []
    current = []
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
    """Parses an NWS ISO 8601 timestamp.

    Args:
        value: e.g. "2026-12-08T14:00:00-08:00", or None.

    Returns:
        A timezone-aware datetime, or None if `value` is missing, malformed,
        or has no UTC offset.
    """
    try:
        parsed = datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else None


def severity_rank(severity):
    """Returns a severity's sort rank.

    Args:
        severity: an NWS severity string, or None.

    Returns:
        int: 0 for Extreme through 4 for Unknown; anything unrecognized
        ranks as Unknown (4).
    """
    try:
        return SEVERITY_ORDER.index(severity)
    except ValueError:
        return len(SEVERITY_ORDER) - 1


def normalize_alerts(geojson, now=None):
    """Turns an /alerts/active response into display-ready alerts.

    Args:
        geojson: the parsed response (a GeoJSON FeatureCollection), or
            anything else — a missing or malformed body yields [].
        now: the current time as an aware datetime; defaults to now (UTC).
            Tests pass a fixed value.

    Returns:
        list[dict]: one per alert, after the filtering, de-duplication and
        sorting the module docstring describes. Each has: ``id`` (str),
        ``event`` (e.g. "Wind Advisory"), ``headline`` (str, may be ""),
        ``severity`` (one of SEVERITY_ORDER), ``urgency``/``certainty``
        (str, may be ""), ``starts`` (aware datetime or None; ``onset``,
        else ``effective``), ``ends`` (aware datetime or None; ``ends``,
        else ``expires``), ``sender`` (e.g. "NWS Seattle WA"), ``area``
        (the affected zones), ``description`` and ``instruction``
        (re-flowed, may be "").
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    features = geojson.get("features") if isinstance(geojson, dict) else None
    alerts = []
    seen = set()
    for feature in features or []:
        props = (feature or {}).get("properties") if isinstance(feature, dict) else None
        if not isinstance(props, dict) or props.get("messageType") == "Cancel":
            continue
        event = (props.get("event") or "").strip()
        if not event:
            continue
        ends = parse_time(props.get("ends")) or parse_time(props.get("expires"))
        if ends is not None and ends <= now:
            continue
        headline = (props.get("headline") or "").strip()
        key = (event, headline)
        if key in seen:
            continue
        seen.add(key)
        severity = props.get("severity")
        alerts.append({
            "id": props.get("id") or feature.get("id") or "",
            "event": event,
            "headline": headline,
            "severity": severity if severity in SEVERITY_ORDER else "Unknown",
            "urgency": props.get("urgency") or "",
            "certainty": props.get("certainty") or "",
            "starts": parse_time(props.get("onset")) or parse_time(props.get("effective")),
            "ends": ends,
            "sender": (props.get("senderName") or "").strip(),
            "area": (props.get("areaDesc") or "").strip(),
            "description": reflow(props.get("description")),
            "instruction": reflow(props.get("instruction")),
        })

    far_future = datetime.datetime.max.replace(tzinfo=datetime.timezone.utc)
    alerts.sort(key=lambda a: (severity_rank(a["severity"]), a["starts"] or far_future))
    return alerts


def get_active_alerts(lat, lon, now=None):
    """Fetches and normalizes the active alerts for a coordinate.

    Args:
        lat: station latitude, decimal degrees.
        lon: station longitude, decimal degrees.
        now: passed to :func:`normalize_alerts`.

    Returns:
        list[dict]: see :func:`normalize_alerts`; [] when nothing is active.

    Raises:
        ApiError: whatever `_forecast._fetch_json` raises (NWS error status,
            timeout, unreachable). NWS answers a point outside its coverage
            with HTTP 400, which surfaces here as ApiError(400).
    """
    return normalize_alerts(_fetch_json(alerts_url(lat, lon)), now=now)


# ---------------------------------------------------------------------------
# HTML rendering, shared by current_weather.py and current_weather_txt.py.
# Each page styles the classes below in its own stylesheet.
# ---------------------------------------------------------------------------

#: CSS class per severity, so each page can colour an alert by it.
SEVERITY_CLASSES = {
    "Extreme": "alert-extreme",
    "Severe": "alert-severe",
    "Moderate": "alert-moderate",
    "Minor": "alert-minor",
    "Unknown": "alert-unknown",
}


def format_alert_time(moment, tz_name):
    """Formats an alert's start or end time in the station's time zone.

    Args:
        moment: an aware datetime, or None.
        tz_name: IANA time zone name; UTC if it's unknown.

    Returns:
        e.g. "Wed Dec 9, 06:30 PST", or "" for None.
    """
    if moment is None:
        return ""
    try:
        local = moment.astimezone(ZoneInfo(tz_name))
    except Exception:  # unknown time zone name: fall back to UTC
        local = moment.astimezone(datetime.timezone.utc)
    # The day is interpolated rather than using %-d, which Windows rejects;
    # the weekday and month come from _i18n so they're in the visitor's language.
    return f"{i18n.weekday_abbr(local)} {i18n.month_day(local)}, {local.strftime('%H:%M %Z')}"


def _paragraphs(text):
    """Renders re-flowed text as escaped <p> elements, one per paragraph.

    Args:
        text: output of :func:`reflow`.

    Returns:
        str: HTML, or "" for empty text.
    """
    return "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip())


def render_alerts_html(alerts, tz_name):
    """Renders the alerts as a list of expandable banners.

    Each alert is a native ``<details>`` element (no JavaScript): the
    summary line shows the event and when it ends; expanding it shows the
    headline, area, description, instructions and issuing office.

    Args:
        alerts: list from :func:`normalize_alerts`.
        tz_name: IANA time zone name for the start/end times.

    Returns:
        str: ``<section class="nws-alerts">`` holding one
        ``<details class="nws-alert alert-<severity>">`` per alert, or ""
        when `alerts` is empty.
    """
    if not alerts:
        return ""
    items = []
    for alert in alerts:
        until = format_alert_time(alert["ends"], tz_name)
        summary = html.escape(alert["event"]) + (f' <span class="alert-until">{html.escape(i18n.tf("until {0}", until))}</span>' if until else "")
        details = []
        if alert["headline"]:
            details.append(f'<p class="alert-headline">{html.escape(alert["headline"])}</p>')
        meta = []
        if alert["starts"] is not None:
            meta.append(html.escape(i18n.tf("From {0}", format_alert_time(alert['starts'], tz_name))))
        if until:
            meta.append(html.escape(i18n.tf("until {0}", until)))
        if meta:
            details.append(f'<p class="alert-meta">{" ".join(meta)}</p>')
        if alert["area"]:
            details.append(f'<p class="alert-meta">{html.escape(i18n.tf("Area: {0}", alert["area"]))}</p>')
        details.append(_paragraphs(alert["description"]))
        if alert["instruction"]:
            details.append(f'<h4>{html.escape(i18n.t("What to do"))}</h4>{_paragraphs(alert["instruction"])}')
        if alert["sender"]:
            details.append(f'<p class="alert-meta">{html.escape(i18n.tf("Issued by {0} · {1} severity", alert["sender"], i18n.t(alert["severity"])))}</p>')
        items.append(
            f'<details class="nws-alert {SEVERITY_CLASSES[alert["severity"]]}">'
            f'<summary><span class="alert-icon" aria-hidden="true">&#9888;</span> {summary}</summary>'
            f'<div class="alert-body">{"".join(details)}</div></details>'
        )
    return f'<section class="nws-alerts" aria-label="{html.escape(i18n.t("National Weather Service alerts"))}">{"".join(items)}</section>'


def build_alerts_html(lat, lon, tz_name, now=None):
    """Fetches and renders the alerts for a page, never raising.

    Args:
        lat, lon: the station's position, or None when it's unknown.
        tz_name: IANA time zone name for the start/end times.
        now: passed to :func:`normalize_alerts`; tests pass a fixed value.

    Returns:
        str: the rendered alerts; "" when the position is unknown, nothing
        is in force, or the position is outside NWS coverage (HTTP 400);
        otherwise, if NWS couldn't be reached or answered with an error, a
        one-line ``<p class="alert-error">`` saying alerts couldn't be
        checked — a missing banner must not be mistaken for "no alerts".
    """
    if lat is None or lon is None:
        return ""
    try:
        alerts = get_active_alerts(lat, lon, now=now)
    except ApiError as exc:
        if exc.status == 400:
            return ""
        return f'<p class="alert-error">Couldn\'t check National Weather Service alerts: {html.escape(exc.message)}</p>'
    except Exception as exc:  # pragma: no cover - defensive fallback
        return f'<p class="alert-error">Couldn\'t check National Weather Service alerts: {html.escape(str(exc))}</p>'
    return render_alerts_html(alerts, tz_name)
