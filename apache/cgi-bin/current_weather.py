#!/usr/bin/env python3
"""CGI endpoint: GET /current_weather

Same data as current_weather_txt.py, but rendered as a graphical dashboard —
a row of icon-led stat tiles instead of a plain table. See
_weather_readings.py for the data fetch/formatting and _weather_icons.py for
the icon set.

Query params:
    device_eui (optional if set as `device_eui` in config.ini) device identifier
"""
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _measurements import degrees_to_compass, ICON_KEYS, uv_risk_tier
from _weather_icons import render_icon
from _weather_readings import as_float, fetch_current_readings, format_time, latest_time

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Current Weather</title>
<style>
  :root {{
    color-scheme: light;
    --page: #f9f9f7;
    --surface: #fcfcfb;
    --ink-primary: #0b0b0b;
    --ink-secondary: #52514e;
    --ink-muted: #898781;
    --border: rgba(11,11,11,0.10);
    --accent: #2a78d6;
    --accent-wash: rgba(42,120,214,0.12);
    --good: #0ca30c;
    --warning: #fab219;
    --serious: #ec835a;
    --critical: #d03b3b;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      color-scheme: dark;
      --page: #0d0d0d;
      --surface: #1a1a19;
      --ink-primary: #ffffff;
      --ink-secondary: #c3c2b7;
      --ink-muted: #898781;
      --border: rgba(255,255,255,0.10);
      --accent: #3987e5;
      --accent-wash: rgba(57,135,229,0.16);
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    background: var(--page); color: var(--ink-primary); margin: 0; padding: 2em 1em;
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  }}
  .wrap {{ max-width: 56em; margin: 0 auto; }}
  h1 {{ font-size: 1.5em; margin: 0 0 0.2em; }}
  .updated {{ color: var(--ink-secondary); font-size: 0.9em; margin: 0 0 1.5em; }}
  .error {{ color: var(--critical); }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 12px; }}
  .tile {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 16px; display: flex; flex-direction: column; gap: 12px;
  }}
  .tile-icon {{
    width: 40px; height: 40px; border-radius: 10px; background: var(--accent-wash);
    color: var(--accent); display: flex; align-items: center; justify-content: center;
  }}
  .tile-label {{ color: var(--ink-secondary); font-size: 0.85em; }}
  .tile-value {{ color: var(--ink-primary); font-size: 1.35em; font-weight: 600; line-height: 1.15; }}
  .tile-sub {{ color: var(--ink-muted); font-size: 0.8em; }}
  .badge {{
    display: inline-flex; align-items: center; font-size: 0.78em; font-weight: 600;
    padding: 2px 9px; border-radius: 999px; width: fit-content;
  }}
  .badge.good {{ background: var(--good); color: #fff; }}
  .badge.warning {{ background: var(--warning); color: #1a1a19; }}
  .badge.serious {{ background: var(--serious); color: #1a1a19; }}
  .badge.critical {{ background: var(--critical); color: #fff; }}
</style>
</head>
<body>
<div class="wrap">
<h1>Current Weather</h1>
{body}
</div>
</body>
</html>
"""


def render_tile(r):
    icon_key = ICON_KEYS.get(r["measurement_id"], "circle")
    label = html.escape(r["label"])
    measurement_id = r["measurement_id"]

    if measurement_id == "4104":  # Wind Direction: rotate the compass needle
        compass = degrees_to_compass(r["value"])
        icon = render_icon(icon_key, rotation=as_float(r["value"]))
        sub = f'<div class="tile-sub">{html.escape(compass)}</div>' if compass else ""
        value = html.escape(r["display"])
        extra = ""
    elif measurement_id == "4190":  # UV Index: add a risk-tier badge
        icon = render_icon(icon_key)
        value = html.escape(r["display"])
        tier = uv_risk_tier(r["value"])
        sub = ""
        extra = f'<span class="badge {tier[0]}">{html.escape(tier[1])}</span>' if tier else ""
    else:
        icon = render_icon(icon_key)
        value = html.escape(r["display"])
        sub = ""
        extra = ""

    return (
        '<div class="tile">'
        f'<div class="tile-icon">{icon}</div>'
        f'<div class="tile-label">{label}</div>'
        f'<div class="tile-value">{value}</div>'
        f"{extra}{sub}"
        "</div>"
    )


def render_page(readings, tz_name="UTC", error=None):
    if error:
        body = f'<p class="error">{html.escape(error)}</p>'
    elif not readings:
        body = "<p>No readings available for this device yet.</p>"
    else:
        parts = []
        latest = latest_time(readings)
        if latest:
            parts.append(f'<p class="updated">As of {html.escape(format_time(latest, tz_name))}</p>')
        parts.append('<div class="grid">')
        parts.extend(render_tile(r) for r in readings)
        parts.append("</div>")
        body = "\n".join(parts)

    return PAGE_TEMPLATE.format(body=body)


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
