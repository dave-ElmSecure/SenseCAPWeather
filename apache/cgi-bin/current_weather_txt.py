#!/usr/bin/env python3
"""CGI endpoint: GET /current_weather_txt

Fetches the latest telemetry from SenseCAP (like view_latest_telemetry_data)
but renders it as a plain human-readable HTML page instead of raw JSON.

Query params:
    device_eui (optional if set as `device_eui` in config.ini) device identifier
"""
import datetime
import html
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _measurements import MEASUREMENT_LABELS, sort_key

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Current Weather</title>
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
<h1>Current Weather{title_suffix}</h1>
{body}
</body>
</html>
"""


def format_time(iso_time):
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except (TypeError, ValueError, AttributeError):
        return iso_time or "an unknown time"


def format_value(value):
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def render_page(device_eui, readings, error=None):
    title_suffix = f" &mdash; {html.escape(device_eui)}" if device_eui else ""
    parts = []
    if error:
        parts.append(f'<p class="error">{html.escape(error)}</p>')
    elif not readings:
        parts.append("<p>No readings available for this device yet.</p>")
    else:
        latest_time = max((r["time"] for r in readings if r["time"]), default=None)
        if latest_time:
            parts.append(f'<p class="updated">As of {html.escape(format_time(latest_time))}</p>')
        parts.append("<table>")
        for r in readings:
            label = html.escape(r["label"])
            value = html.escape(format_value(r["value"]))
            unit = html.escape(r["unit"])
            parts.append(f"<tr><th>{label}</th><td>{value} {unit}</td></tr>")
        parts.append("</table>")

    return PAGE_TEMPLATE.format(title_suffix=title_suffix, body="\n".join(parts))


def main():
    device_eui = ""
    try:
        config = common.load_config()
        params = common.get_query_params()
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])

        status, body = common.fetch_sensecap(
            "view_latest_telemetry_data", {"device_eui": device_eui}, config
        )
        if status != 200:
            common.respond_html(status, render_page(device_eui, [], error=f"SenseCAP returned HTTP {status}"))
            return

        payload = json.loads(body)
        if str(payload.get("code")) != "0":
            message = payload.get("msg") or "SenseCAP returned an error"
            common.respond_html(200, render_page(device_eui, [], error=message))
            return

        readings = []
        for channel in payload.get("data", []):
            for point in channel.get("points", []):
                measurement_id = str(point.get("measurement_id"))
                label, unit = MEASUREMENT_LABELS.get(
                    measurement_id, (f"Measurement {measurement_id}", "")
                )
                readings.append(
                    {
                        "measurement_id": measurement_id,
                        "label": label,
                        "unit": unit,
                        "value": point.get("measurement_value"),
                        "time": point.get("time"),
                    }
                )
        readings.sort(key=lambda r: sort_key(r["measurement_id"]))

        common.respond_html(200, render_page(device_eui, readings))
    except common.ApiError as exc:
        common.respond_html(exc.status, render_page(device_eui, [], error=exc.message))
    except Exception as exc:  # pragma: no cover - defensive fallback
        common.respond_html(500, render_page(device_eui, [], error=f"Unexpected error: {exc}"))


if __name__ == "__main__":
    main()
