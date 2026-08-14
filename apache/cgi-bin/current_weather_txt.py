#!/usr/bin/env python3
"""CGI endpoint: GET /current_weather_txt

Fetches the latest telemetry from SenseCAP (like view_latest_telemetry_data)
but renders it as a plain human-readable HTML page instead of raw JSON. For
an icon/graphics-based dashboard of the same data, see current_weather.py.
The page title/heading is "SenseCAP Weather" plus " - <device name>" when
SenseCAP has a name on file for the device (Device Management API's
view_devices — see _device_position.py's get_device_name(), 24h-cached same
as the device position current_weather.py uses); omitted otherwise.

Query params:
    device_eui (optional if set as `device_eui` in config.ini) device identifier
"""
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _device_position import get_device_name
from _weather_readings import fetch_current_readings, format_time, latest_time

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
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
</style>
</head>
<body>
<h1>{page_title}</h1>
{body}
</body>
</html>
"""


def render_page(readings, tz_name="UTC", error=None, device_name=None):
    parts = []
    if error:
        parts.append(f'<p class="error">{html.escape(error)}</p>')
    elif not readings:
        parts.append("<p>No readings available for this device yet.</p>")
    else:
        latest = latest_time(readings)
        if latest:
            parts.append(f'<p class="updated">As of {html.escape(format_time(latest, tz_name))}</p>')
        parts.append("<table>")
        for r in readings:
            label = html.escape(r["label"])
            display = html.escape(r["display"])
            parts.append(f"<tr><th>{label}</th><td>{display}</td></tr>")
        parts.append("</table>")

    page_title = "SenseCAP Weather" + (f" - {device_name}" if device_name else "")
    return PAGE_TEMPLATE.format(body="\n".join(parts), page_title=html.escape(page_title))


def main():
    tz_name = "UTC"
    try:
        config = common.load_config()
        tz_name = config["timezone"]
        params = common.get_query_params()
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])

        readings, error, status = fetch_current_readings(config, device_eui)

        device_name = None
        if not error:
            try:
                device_name = get_device_name(device_eui, config)
            except Exception:
                device_name = None  # title just omits the " - <name>" suffix

        common.respond_html(status, render_page(readings, tz_name, error=error, device_name=device_name))
    except common.ApiError as exc:
        common.respond_html(exc.status, render_page([], tz_name, error=exc.message))
    except Exception as exc:  # pragma: no cover - defensive fallback
        common.respond_html(500, render_page([], tz_name, error=f"Unexpected error: {exc}"))


if __name__ == "__main__":
    main()
