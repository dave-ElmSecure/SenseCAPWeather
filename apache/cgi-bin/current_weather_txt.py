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
from zoneinfo import ZoneInfo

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
<h1>Current Weather</h1>
{body}
</body>
</html>
"""


def format_time(iso_time, tz_name):
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return iso_time or "an unknown time"
    try:
        local_dt = dt.astimezone(ZoneInfo(tz_name))
    except Exception:  # unknown tz name; fall back to UTC rather than failing the page
        local_dt = dt.astimezone(datetime.timezone.utc)
    return local_dt.strftime("%b %-d, %Y %H:%M:%S %Z")


def format_value(value):
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_temperature_c(value, unit):
    celsius = as_float(value)
    if celsius is None:
        return f"{format_value(value)} {unit}".rstrip()
    fahrenheit = celsius * 9 / 5 + 32
    return f"{format_value(round(celsius, 1))} °C / {format_value(round(fahrenheit, 1))} °F"


def format_pressure_pa_as_mmhg(value, unit):
    pascals = as_float(value)
    if pascals is None:
        return f"{format_value(value)} {unit}".rstrip()
    mmhg = pascals / 133.322
    return f"{format_value(round(mmhg, 1))} mmHg"


def format_speed_ms_as_knots(value, unit):
    meters_per_second = as_float(value)
    if meters_per_second is None:
        return f"{format_value(value)} {unit}".rstrip()
    knots = meters_per_second * 1.943844
    return f"{format_value(round(knots, 1))} kn"


# Per-measurement display overrides: measurement_id -> (raw_value, unit) -> display string.
# Anything not listed here falls back to "<value> <unit>".
MEASUREMENT_FORMATTERS = {
    "4097": format_temperature_c,  # Air Temperature: show both C and F
    "4101": format_pressure_pa_as_mmhg,  # Barometric Pressure: Pa -> mmHg
    "4105": format_speed_ms_as_knots,  # Wind Speed: m/s -> knots
    "4191": format_speed_ms_as_knots,  # Peak Wind Gust: m/s -> knots
}


def format_reading(measurement_id, value, unit):
    formatter = MEASUREMENT_FORMATTERS.get(measurement_id)
    if formatter:
        return formatter(value, unit)
    return f"{format_value(value)} {unit}".rstrip()


def render_page(readings, tz_name="UTC", error=None):
    parts = []
    if error:
        parts.append(f'<p class="error">{html.escape(error)}</p>')
    elif not readings:
        parts.append("<p>No readings available for this device yet.</p>")
    else:
        latest_time = max((r["time"] for r in readings if r["time"]), default=None)
        if latest_time:
            parts.append(f'<p class="updated">As of {html.escape(format_time(latest_time, tz_name))}</p>')
        parts.append("<table>")
        for r in readings:
            label = html.escape(r["label"])
            display = html.escape(r["display"])
            parts.append(f"<tr><th>{label}</th><td>{display}</td></tr>")
        parts.append("</table>")

    return PAGE_TEMPLATE.format(body="\n".join(parts))


def main():
    device_eui = ""
    tz_name = "UTC"
    try:
        config = common.load_config()
        tz_name = config["timezone"]
        params = common.get_query_params()
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])

        status, body = common.fetch_sensecap(
            "view_latest_telemetry_data", {"device_eui": device_eui}, config
        )
        if status != 200:
            common.respond_html(
                status, render_page([], tz_name, error=f"SenseCAP returned HTTP {status}")
            )
            return

        payload = json.loads(body)
        if str(payload.get("code")) != "0":
            message = payload.get("msg") or "SenseCAP returned an error"
            common.respond_html(200, render_page([], tz_name, error=message))
            return

        readings = []
        for channel in payload.get("data", []):
            for point in channel.get("points", []):
                measurement_id = str(point.get("measurement_id"))
                label, unit = MEASUREMENT_LABELS.get(
                    measurement_id, (f"Measurement {measurement_id}", "")
                )
                value = point.get("measurement_value")
                readings.append(
                    {
                        "measurement_id": measurement_id,
                        "label": label,
                        "display": format_reading(measurement_id, value, unit),
                        "time": point.get("time"),
                    }
                )
        readings.sort(key=lambda r: sort_key(r["measurement_id"]))

        common.respond_html(200, render_page(readings, tz_name))
    except common.ApiError as exc:
        common.respond_html(exc.status, render_page([], tz_name, error=exc.message))
    except Exception as exc:  # pragma: no cover - defensive fallback
        common.respond_html(500, render_page([], tz_name, error=f"Unexpected error: {exc}"))


if __name__ == "__main__":
    main()
