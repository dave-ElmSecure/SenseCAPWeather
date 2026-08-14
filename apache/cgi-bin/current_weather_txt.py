#!/usr/bin/env python3
"""CGI endpoint: GET /current_weather_txt

Fetches the latest telemetry from SenseCAP (like view_latest_telemetry_data)
but renders it as a plain human-readable HTML page instead of raw JSON. For
an icon/graphics-based dashboard of the same data, see current_weather.py.

Query params:
    device_eui (optional if set as `device_eui` in config.ini) device identifier
"""
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _weather_readings import fetch_current_readings, format_time, latest_time

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>SenseCAP Weather</title>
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
<h1>SenseCAP Weather</h1>
{body}
</body>
</html>
"""


def render_page(readings, tz_name="UTC", error=None):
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

    return PAGE_TEMPLATE.format(body="\n".join(parts))


def main():
    tz_name = "UTC"
    try:
        config = common.load_config()
        tz_name = config["timezone"]
        params = common.get_query_params()
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])

        readings, error, status = fetch_current_readings(config, device_eui)
        common.respond_html(status, render_page(readings, tz_name, error=error))
    except common.ApiError as exc:
        common.respond_html(exc.status, render_page([], tz_name, error=exc.message))
    except Exception as exc:  # pragma: no cover - defensive fallback
        common.respond_html(500, render_page([], tz_name, error=f"Unexpected error: {exc}"))


if __name__ == "__main__":
    main()
