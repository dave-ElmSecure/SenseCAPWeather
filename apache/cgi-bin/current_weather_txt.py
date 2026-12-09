#!/usr/bin/env python3
"""CGI endpoint: GET /current_weather_txt

Fetches the latest telemetry from SenseCAP (like view_latest_telemetry_data)
but renders it as a plain human-readable HTML page instead of raw JSON. For
an icon/graphics-based dashboard of the same data, see current_weather.py.
The page title/heading is "SenseCAP Weather" plus " - <device name>" when
SenseCAP has a name on file for the device (Device Management API's
view_devices — see _device_position.py's get_device_name(), 24h-cached same
as the device position current_weather.py uses); omitted otherwise. Any
National Weather Service alerts in force for the station's registered
position are listed above the readings, as on current_weather.py (see
_nws_alerts.py).

Query params:
    device_eui (optional if set as `device_eui` in config.ini) device identifier
"""
import html
import os
import sys
import time

# Make sibling modules (the `_common`/`_device_position`/`_weather_readings`
# helpers, etc.) importable regardless of the CGI process's working
# directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
import _i18n as i18n
from _device_position import get_device_name, get_device_position
from _nws_alerts import build_alerts_html
from _station_status import fetch_station_status, station_warnings, warning_message
from _unit_preferences import current_units
from _weather_readings import fetch_current_readings, format_time, latest_time, parse_iso_to_epoch_ms

# HTML skeleton for the whole page. `{page_title}` fills both the <title>
# and the <h1>; `{body}` fills the page's main content (either the readings
# table or an error message), assembled in render_page() below.
PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<title>{page_title}</title>
<style>
  body {{ font-family: -apple-system, Helvetica, Arial, sans-serif; max-width: 32em;
         margin: 2em auto; padding: 0 1em; color: #222; }}
  h1 {{ font-size: 1.4em; }}
  .updated {{ color: #666; font-size: 0.9em; }}
  table {{ border-collapse: collapse; width: 100%; margin-top: 1em; }}
  th, td {{ text-align: left; padding: 0.4em 0.6em; border-bottom: 1px solid #ddd; }}
  th {{ font-weight: 600; color: #444; width: 55%; }}
  .error {{ color: #b00020; }}
  .warning {{ color: #9a5200; font-size: 0.9em; }}
  .nws-alert {{ border-left: 5px solid #898781; padding: 0.3em 0.7em; margin: 0.6em 0; background: #f6f6f4; }}
  .nws-alert summary {{ cursor: pointer; font-weight: 600; }}
  .nws-alert .alert-until {{ font-weight: 400; color: #666; font-size: 0.9em; }}
  .nws-alert .alert-body {{ font-size: 0.9em; }}
  .nws-alert .alert-meta {{ color: #666; }}
  .nws-alert h4 {{ margin: 0.8em 0 0.3em; font-size: 1em; }}
  .alert-extreme {{ border-left-color: #8e24aa; }}
  .alert-severe {{ border-left-color: #d03b3b; }}
  .alert-moderate {{ border-left-color: #ec835a; }}
  .alert-minor {{ border-left-color: #fab219; }}
  .alert-error {{ color: #888; font-size: 0.85em; }}
</style>
</head>
<body>
<h1>{page_title}</h1>
{body}
</body>
</html>
"""


def render_page(readings, tz_name="UTC", error=None, device_name=None, warnings=None, now_ms=None, alerts_html=""):
    """Render the full HTML page for one set of (or a failed) reading fetch.

    Args:
        readings: list of reading dicts (each with "label" and "display"
            keys, per `_weather_readings.fetch_current_readings`) to show as
            a table; ignored when `error` is set.
        tz_name: IANA timezone name used to format the "As of ..." freshness
            line via `_weather_readings.format_time`. Defaults to "UTC".
        error: human-readable error message to show instead of a table, or
            None for the success path.
        device_name: the station's SenseCAP display name to append to the
            page title as " - <device_name>", or None to omit the suffix
            (e.g. when SenseCAP has no name on file, or the lookup failed).
        warnings: station warnings from `_station_status.station_warnings`,
            shown one per line under the "As of" line; None/[] for none.
        now_ms: the current epoch ms, for the warnings' "… ago"; defaults
            to now.
        alerts_html: pre-rendered National Weather Service alerts from
            `_nws_alerts.build_alerts_html`, shown above the readings table.
            Defaults to "".

    Returns:
        A complete HTML document as a string, ready to hand to
        `common.respond_html`.
    """
    parts = []
    if error:
        parts.append(f'<p class="error">{html.escape(error)}</p>')
    elif not readings:
        parts.append(f"<p>{html.escape(i18n.t('No readings available for this device yet.'))}</p>")
    else:
        latest = latest_time(readings)
        if latest:
            parts.append(f'<p class="updated">{html.escape(i18n.tf("As of {0}", format_time(latest, tz_name)))}</p>')
        if warnings:
            now_ms = round(time.time() * 1000) if now_ms is None else now_ms
            since_text = format_time(latest, tz_name)
            for w in warnings:
                parts.append(f'<p class="warning">&#9888; {html.escape(warning_message(w, now_ms, since_text))}</p>')
        parts.append(alerts_html)
        parts.append("<table>")
        for r in readings:
            label = html.escape(r["label"])
            display = html.escape(r["display"])
            parts.append(f"<tr><th>{label}</th><td>{display}</td></tr>")
        parts.append("</table>")

    page_title = "SenseCAP Weather" + (f" - {device_name}" if device_name else "")
    return PAGE_TEMPLATE.format(lang=i18n.html_lang(), body="\n".join(parts), page_title=html.escape(page_title))


def main():
    """Handle one CGI invocation of this endpoint end to end.

    Loads config, parses the query string, resolves the device EUI, fetches
    the current readings and (best-effort) the device's display name, and
    writes the rendered HTML page as the HTTP response — either the
    successful page, a structured error page for a known `common.ApiError`,
    or a generic 500 error page for anything unexpected. Takes no arguments
    and returns nothing; all input/output happens through the CGI
    environment (`common.get_query_params`) and stdout
    (`common.respond_html`).
    """
    # Default timezone used if config loading itself fails before it can set
    # a real one, so the exception handlers below still have something
    # valid to pass to render_page().
    tz_name = "UTC"
    try:
        config = common.load_config()
        tz_name = config["timezone"]
        params = common.get_query_params()
        # Required by SenseCAP; falls back to config.ini's `device_eui`
        # when the caller doesn't supply one explicitly.
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])

        # Honors whatever units the visitor last picked on current_weather.py
        # (a browser cookie — see _unit_preferences.py) even though this
        # page has no unit-picker UI of its own.
        readings, error, status = fetch_current_readings(config, device_eui, current_units())

        device_name = None
        warnings = None
        alerts_html = ""
        if not error:
            try:
                device_name = get_device_name(device_eui, config)
            except Exception:
                device_name = None  # title just omits the " - <name>" suffix
            try:
                station_status = fetch_station_status(device_eui, config)
            except Exception:
                station_status = None  # staleness is still checked from the readings alone
            warnings = station_warnings(
                parse_iso_to_epoch_ms(latest_time(readings)), station_status, round(time.time() * 1000)
            )
            try:
                lat, lon = get_device_position(device_eui, config)
            except Exception:
                lat = lon = None  # no position on file: no alerts section
            alerts_html = build_alerts_html(lat, lon, tz_name)

        common.respond_html(
            status,
            render_page(readings, tz_name, error=error, device_name=device_name, warnings=warnings, alerts_html=alerts_html),
        )
    except common.ApiError as exc:
        # A known, well-formed failure — render an error page rather than
        # raw JSON, matching this endpoint's HTML-only contract.
        common.respond_html(exc.status, render_page([], tz_name, error=exc.message))
    except Exception as exc:  # pragma: no cover - defensive fallback
        # Anything unforeseen: don't crash the CGI process silently, render
        # a generic 500 error page with the exception text for debugging.
        common.respond_html(500, render_page([], tz_name, error=i18n.tf("Unexpected error: {0}", exc)))


if __name__ == "__main__":
    # Entry point when Apache/mod_cgi executes this file directly.
    main()
