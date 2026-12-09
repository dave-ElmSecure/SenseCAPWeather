#!/usr/bin/env python3
"""CGI endpoint: GET /current_weather

Same data as current_weather_txt.py, but rendered as a graphical dashboard —
a row of icon-led stat tiles instead of a plain table. Clicking a tile opens
a modal with a smoothed line chart of that measurement's history (24h / 7
days / 30 days), fetched from weather_history.py (which itself wraps
SenseCAP's list_telemetry_data). Below the tiles, a 24-hour and 7-day
forecast from the National Weather Service (SenseCAP has no forecast API of
its own) — see _forecast.py. The tile grid also includes an Air Quality tile
sourced from Open-Meteo (SenseCAP has no air-quality sensor on this device
either) — see _air_quality.py. Both the forecast and the Air Quality tile
need a location, which comes from the station's own registered position on
SenseCAP (Device Management API's view_devices) — see _device_position.py —
rather than from config.ini. That same position is used to show any National
Weather Service alerts in force (watches, warnings, advisories) as banners
above the tiles — see _nws_alerts.py. The page title/heading is "SenseCAP Weather"
plus " - <device name>" when SenseCAP has a name on file for the device
(same view_devices call, see _device_position.py's get_device_name()); the
suffix is just omitted otherwise. See _weather_readings.py for the data
fetch/formatting and _weather_icons.py for the icon set.

Query params:
    device_eui (optional if set as `device_eui` in config.ini) device identifier
"""
import datetime
import html
import json
import os
import sys
import time
from zoneinfo import ZoneInfo

# Make sibling modules (the `_common`/`_air_quality`/`_device_position`/
# `_forecast`/`_measurements`/`_weather_icons`/`_weather_readings` helpers,
# etc.) importable regardless of the CGI process's working directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
import _i18n as i18n
from _air_quality import aqi_tier, get_air_quality, get_air_quality_forecast, get_air_quality_history, nearest_hourly_aqi
from _device_position import get_device_name, get_device_position
from _forecast import format_day_label, format_hour_label, get_daily_forecast, get_hourly_forecast
from _nws_alerts import build_alerts_html
from _measurements import degrees_to_compass, ICON_KEYS, uv_risk_tier
from _weather_icons import render_icon
from _dashboard_cards import (
    render_derived_card, render_radar_section, render_records_card, render_sun_moon_card, render_wind_rose_card,
)
from _records import get_records
from _unit_preferences import current_units
from _station_status import fetch_station_status, station_warnings, warning_message
from _weather_readings import (
    as_float, feels_like_c, fetch_current_readings, fetch_daily_summary, format_reading, format_time, format_trend,
    latest_time, parse_iso_to_epoch_ms, trend_direction,
)

# Full HTML document template for the dashboard: page chrome, CSS custom
# properties (light palette on :root, dark overrides under
# prefers-color-scheme), the stat-tile/forecast-card layout, the history
# chart modal markup, and the client-side JS that drives it (chart
# rendering, tile click handling, range-button switching). Doubled `{{`/`}}`
# throughout the CSS/JS are literal braces escaped for `str.format`; the
# only real substitution points are `{lang}`, `{page_title}`, `{units_row}`,
# `{body}`, `{device_eui_json}`, `{tz_name_json}`, `{i18n_json}` (the
# script's own translated text) and `{t[...]}` (the chart dialog's
# translated text, from _template_text()), filled in by render_page() below.
PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{page_title}</title>
<style>
  :root {{
    color-scheme: light;
    --page: #f9f9f7;
    --surface: #fcfcfb;
    --ink-primary: #0b0b0b;
    --ink-secondary: #52514e;
    --ink-muted: #898781;
    --border: rgba(11,11,11,0.10);
    --grid: #e1e0d9;
    --axis: #c3c2b7;
    --accent: #2a78d6;
    --accent-wash: rgba(42,120,214,0.12);
    --good: #0ca30c;
    --warning: #fab219;
    --serious: #ec835a;
    --critical: #d03b3b;
    --warning-ink: #9a5200;
    --overlay: rgba(11,11,11,0.5);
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
      --grid: #2c2c2a;
      --axis: #383835;
      --accent: #3987e5;
      --accent-wash: rgba(57,135,229,0.16);
      --warning-ink: #f09a3e;
      --overlay: rgba(0,0,0,0.6);
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    background: var(--page); color: var(--ink-primary); margin: 0; padding: 2em 1em;
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  }}
  .wrap {{ max-width: 56em; margin: 0 auto; }}
  h1 {{ font-size: 1.5em; margin: 0 0 0.2em; }}
  .unit-row {{
    display: flex; flex-wrap: wrap; gap: 14px; align-items: center;
    margin: 0 0 1.2em; font-size: 0.82em; color: var(--ink-secondary);
  }}
  .unit-row label {{ display: inline-flex; align-items: center; gap: 5px; }}
  .unit-row select {{
    background: var(--surface); color: var(--ink-primary); border: 1px solid var(--border);
    border-radius: 6px; padding: 3px 6px; font: inherit;
  }}
  .updated {{ color: var(--ink-secondary); font-size: 0.9em; margin: 0 0 1.5em; }}
  .error {{ color: var(--critical); }}
  /* Station warnings (no new readings, offline, low battery), under "As of". */
  .station-warning {{ color: var(--warning-ink); font-size: 0.9em; margin: -1em 0 1.5em; }}
  .station-warning p {{ margin: 0 0 0.3em; }}
  /* National Weather Service alerts (see _nws_alerts.py), above the tiles.
     Each is a <details> banner with a severity-coloured left edge. */
  .nws-alerts {{ display: flex; flex-direction: column; gap: 8px; margin: 0 0 1.5em; }}
  .nws-alert {{
    background: var(--surface); border: 1px solid var(--border); border-left: 6px solid var(--alert-colour);
    border-radius: 10px; padding: 10px 14px;
  }}
  .nws-alert summary {{ cursor: pointer; font-weight: 600; list-style-position: outside; }}
  .nws-alert .alert-icon {{ color: var(--alert-colour); }}
  .nws-alert .alert-until {{ font-weight: 400; color: var(--ink-secondary); font-size: 0.9em; }}
  .nws-alert .alert-body {{ font-size: 0.9em; margin-top: 8px; }}
  .nws-alert .alert-body p {{ margin: 0 0 0.6em; }}
  .nws-alert .alert-body h4 {{ margin: 0.8em 0 0.3em; font-size: 1em; }}
  .nws-alert .alert-headline {{ font-weight: 600; }}
  .nws-alert .alert-meta {{ color: var(--ink-secondary); }}
  .alert-extreme {{ --alert-colour: #8e24aa; }}
  .alert-severe {{ --alert-colour: var(--critical); }}
  .alert-moderate {{ --alert-colour: var(--serious); }}
  .alert-minor {{ --alert-colour: var(--warning); }}
  .alert-unknown {{ --alert-colour: var(--ink-muted); }}
  .alert-error {{ color: var(--ink-muted); font-size: 0.85em; margin: -1em 0 1.5em; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 12px; }}
  .tile {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 16px; display: flex; flex-direction: column; gap: 12px;
    text-align: left; font: inherit; color: inherit;
  }}
  .tile[role="button"] {{ cursor: pointer; }}
  .tile[role="button"]:hover {{ border-color: var(--accent); }}
  .tile[role="button"]:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
  .tile-icon {{
    width: 40px; height: 40px; border-radius: 10px; background: var(--accent-wash);
    color: var(--accent); display: flex; align-items: center; justify-content: center;
  }}
  .tile-label {{ color: var(--ink-secondary); font-size: 0.85em; }}
  .tile-value {{ color: var(--ink-primary); font-size: 1.35em; font-weight: 600; line-height: 1.15; }}
  .tile-sub {{ color: var(--ink-muted); font-size: 0.8em; }}
  /* "↓ low  ↑ high" for the last 24 hours, under a tile's value. */
  .tile-extremes {{ color: var(--ink-secondary); font-size: 0.78em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  /* The 3-hour trend ("↗ +1.2 hPa in 3h") and "Feels like" lines; they sit
     tighter to the low/high line than the tile's 12px gap. */
  .tile-trend, .tile-feels {{ color: var(--ink-secondary); font-size: 0.78em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: -8px; }}
  .badge {{
    display: inline-flex; align-items: center; font-size: 0.78em; font-weight: 600;
    padding: 2px 9px; border-radius: 999px; width: fit-content;
  }}
  .badge.good {{ background: var(--good); color: #fff; }}
  .badge.warning {{ background: var(--warning); color: #1a1a19; }}
  .badge.serious {{ background: var(--serious); color: #1a1a19; }}
  .badge.critical {{ background: var(--critical); color: #fff; }}

  .forecast-section {{ margin-top: 28px; }}
  .forecast-section h2 {{ font-size: 1.1em; margin: 0 0 10px; }}
  .forecast-error {{ color: var(--ink-muted); font-size: 0.85em; }}
  .hourly-row {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(72px, 1fr)); gap: 10px; margin-bottom: 24px; }}
  .hour-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 12px; padding: 10px 6px; text-align: center; display: flex; flex-direction: column; gap: 4px;
  }}
  .hour-card .h-time {{ color: var(--ink-secondary); font-size: 0.75em; }}
  .hour-card .h-icon {{ color: var(--accent); margin: 2px auto; width: 24px; height: 24px; }}
  .hour-card .h-temp {{ font-weight: 600; font-size: 0.95em; }}
  .hour-card .h-pop {{ color: var(--accent); font-size: 0.72em; }}
  .hour-card .h-wind {{ color: var(--ink-secondary); font-size: 0.7em; }}
  .hour-card .h-gust {{ color: var(--ink-muted); font-size: 0.68em; }}
  .hour-card .h-aqi {{ font-size: 0.72em; font-weight: 600; }}
  .daily-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(122px, 1fr)); gap: 10px; }}
  .day-card {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 14px 10px; text-align: center; display: flex; flex-direction: column; gap: 6px;
  }}
  .day-card .d-name {{ color: var(--ink-secondary); font-size: 0.82em; font-weight: 600; }}
  .day-card .d-icon {{ color: var(--accent); margin: 2px auto; }}
  .day-card .d-temps {{ font-size: 0.95em; }}
  .day-card .d-temps .hi {{ font-weight: 600; color: var(--ink-primary); }}
  .day-card .d-temps .lo {{ color: var(--ink-muted); margin-left: 5px; }}
  .day-card .d-wind {{ color: var(--ink-secondary); font-size: 0.78em; }}
  .day-card .d-gust {{ color: var(--ink-muted); font-size: 0.72em; }}
  .day-card .badge {{ margin: 0 auto; }}
  .day-card .d-desc {{ color: var(--ink-muted); font-size: 0.72em; line-height: 1.3; }}

  /* Sun & Moon, Derived, Records, Wind Rose and Radar cards (see _dashboard_cards.py). */
  .card-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 12px; margin-top: 28px; }}
  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px; }}
  .card h3 {{ font-size: 0.95em; margin: 0 0 10px; }}
  .card-row {{ display: flex; justify-content: space-between; gap: 10px; font-size: 0.88em; padding: 4px 0;
               border-bottom: 1px solid var(--border); }}
  .card-row:last-of-type {{ border-bottom: none; }}
  .card-row span:first-child {{ color: var(--ink-secondary); }}
  .card-row span:last-child {{ font-weight: 600; text-align: right; font-variant-numeric: tabular-nums; }}
  .card-date {{ color: var(--ink-muted); font-weight: 400; font-size: 0.9em; margin-left: 4px; }}
  .card-note {{ color: var(--ink-muted); font-size: 0.78em; margin: 8px 0 0; }}
  .moon-phase {{ display: flex; gap: 12px; align-items: center; margin-top: 10px; }}
  .moon-name {{ font-weight: 600; font-size: 0.92em; }}
  .moon-phase .card-note {{ margin: 2px 0 0; }}
  .moon-dark {{ fill: var(--grid); }}
  .moon-lit {{ fill: #f2e6b8; }}
  .rose-ranges {{ display: flex; gap: 6px; justify-content: center; margin: 0 0 8px; }}
  .rose-body {{ transition: opacity 0.15s; }}
  .wind-rose {{ display: block; width: 100%; max-width: 240px; margin: 0 auto; }}
  .rose-ring {{ fill: none; stroke: var(--grid); stroke-width: 1; }}
  .rose-label {{ fill: var(--ink-muted); font-size: 11px; }}
  .rose-legend {{ display: flex; flex-wrap: wrap; gap: 4px 10px; justify-content: center; font-size: 0.72em;
                  color: var(--ink-secondary); margin-top: 6px; }}
  .rose-key i {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 4px; vertical-align: -1px; }}
  .radar-card {{ margin-top: 12px; }}
  .radar-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; }}
  .radar-head h3 {{ margin: 0; }}
  .radar-controls {{ display: flex; align-items: center; gap: 8px; }}
  .radar-controls .card-note {{ margin: 0; }}
  .radar-map {{ height: 360px; border-radius: 10px; margin-top: 10px; z-index: 0; }}

  .overlay {{
    position: fixed; inset: 0; background: var(--overlay); display: flex;
    align-items: center; justify-content: center; padding: 1em; z-index: 100;
  }}
  .overlay[hidden] {{ display: none; }}
  .modal {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
    width: min(720px, 100%); max-height: 90vh; overflow: auto; padding: 20px;
    box-shadow: 0 20px 60px rgba(0,0,0,0.35);
  }}
  .modal-header {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
  .modal-header h2 {{ font-size: 1.15em; margin: 0; }}
  .modal-close {{
    background: none; border: none; color: var(--ink-secondary); font-size: 1.4em;
    line-height: 1; cursor: pointer; padding: 4px 8px; border-radius: 8px;
  }}
  .modal-close:hover {{ color: var(--ink-primary); background: var(--accent-wash); }}
  .range-row {{ display: flex; gap: 8px; margin: 14px 0 16px; }}
  .range-btn {{
    background: transparent; border: 1px solid var(--border); color: var(--ink-secondary);
    padding: 6px 12px; border-radius: 999px; font-size: 0.85em; cursor: pointer; font: inherit;
  }}
  .range-btn:hover {{ border-color: var(--accent); }}
  .range-btn.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  /* Min/max of exactly what the chart is plotting for the selected range
     (filled in by showExtremes() below; hidden while nothing is plotted). */
  .chart-extremes {{ display: flex; justify-content: space-between; margin: 0 0 12px; }}
  .chart-extremes[hidden] {{ display: none; }}
  .chart-extremes .ext-title {{ color: var(--ink-muted); font-size: 0.8em; }}
  .chart-extremes .ext-value {{ color: var(--ink-primary); font-weight: 600; font-size: 1.05em; font-variant-numeric: tabular-nums; }}
  .chart-extremes .ext-max {{ text-align: right; }}
  .chart-extremes {{ align-items: center; gap: 8px; }}
  /* Rain (Last 24h) only: the rain that fell across exactly what the chart
     is showing (filled in by showRainTotal() below; hidden for every other
     chart and while nothing is plotted). */
  .chart-rain-total {{ text-align: center; margin: -4px 0 12px; }}
  .chart-rain-total[hidden] {{ display: none; }}
  .chart-rain-total .ext-title {{ color: var(--ink-muted); font-size: 0.8em; margin-right: 6px; }}
  .chart-rain-total .ext-value {{ color: var(--ink-primary); font-weight: 600; font-size: 1.05em; font-variant-numeric: tabular-nums; }}
  .zoom-controls {{ display: flex; gap: 4px; flex-wrap: wrap; justify-content: center; }}
  .zoom-btn {{
    background: transparent; border: 1px solid var(--border); color: var(--ink-secondary);
    padding: 3px 9px; border-radius: 8px; font: inherit; font-size: 0.8em; cursor: pointer;
  }}
  .zoom-btn:hover:not(:disabled) {{ border-color: var(--accent); color: var(--ink-primary); }}
  .zoom-btn:disabled {{ opacity: 0.35; cursor: default; }}
  .zoom-selection {{ fill: var(--accent); opacity: 0.18; pointer-events: none; }}
  .chart-body {{ position: relative; }}
  .chart-status {{ text-align: center; color: var(--ink-muted); padding: 48px 0; font-size: 0.9em; }}
  .chart-status[hidden] {{ display: none; }}
  #chartSvg {{ width: 100%; aspect-ratio: 640 / 280; display: block; transition: opacity 0.15s ease; }}
  .axis-label {{ fill: var(--ink-muted); font-size: 11px; }}
  .grid-line {{ stroke: var(--grid); stroke-width: 1; }}
  .baseline {{ stroke: var(--axis); stroke-width: 1; }}
  .chart-line {{ fill: none; stroke: var(--accent); stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }}
  .chart-area {{ fill: var(--accent); opacity: 0.12; stroke: none; }}
  .crosshair-line {{ stroke: var(--ink-muted); stroke-width: 1; opacity: 0; pointer-events: none; }}
  .hover-dot {{ fill: var(--accent); stroke: var(--surface); stroke-width: 2; opacity: 0; pointer-events: none; }}
  .hit-area {{ fill: transparent; cursor: crosshair; }}
  .chart-tooltip {{
    position: absolute; pointer-events: none; background: var(--surface); border: 1px solid var(--border);
    border-radius: 8px; padding: 6px 10px; font-size: 0.8em; box-shadow: 0 4px 14px rgba(0,0,0,0.18);
    transform: translate(-50%, -115%); white-space: nowrap; display: none;
  }}
  .chart-tooltip .tt-value {{ color: var(--ink-primary); font-weight: 600; }}
  .chart-tooltip .tt-time {{ color: var(--ink-secondary); }}
</style>
</head>
<body>
<div class="wrap">
<h1>{page_title}</h1>
{units_row}
{body}
</div>

<div class="overlay" id="chartOverlay" hidden>
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="chartTitle">
    <div class="modal-header">
      <h2 id="chartTitle">&nbsp;</h2>
      <button type="button" class="modal-close" id="chartClose" aria-label="{t[close]}">&times;</button>
    </div>
    <div class="range-row" role="tablist" aria-label="{t[time_range]}">
      <button type="button" class="range-btn" data-range="24h" role="tab">{t[h24]}</button>
      <button type="button" class="range-btn" data-range="7d" role="tab">{t[week]}</button>
      <button type="button" class="range-btn" data-range="30d" role="tab">{t[month]}</button>
    </div>
    <div class="chart-extremes" id="chartExtremes" hidden>
      <div class="ext-min"><div class="ext-title">&darr; {t[min]}</div><div class="ext-value" id="chartMin"></div></div>
      <div class="zoom-controls" role="group" aria-label="{t[zoom]}">
        <button type="button" class="zoom-btn" id="zoomLeft" aria-label="{t[earlier]}" title="{t[earlier]}">&#9664;</button>
        <button type="button" class="zoom-btn" id="zoomOut" aria-label="{t[zoom_out]}" title="{t[zoom_out]}">&minus;</button>
        <button type="button" class="zoom-btn" id="zoomIn" aria-label="{t[zoom_in]}" title="{t[zoom_in_drag]}">+</button>
        <button type="button" class="zoom-btn" id="zoomRight" aria-label="{t[later]}" title="{t[later]}">&#9654;</button>
        <button type="button" class="zoom-btn" id="zoomReset" title="{t[whole_range]}">{t[reset]}</button>
      </div>
      <div class="ext-max"><div class="ext-title">&uarr; {t[max]}</div><div class="ext-value" id="chartMax"></div></div>
    </div>
    <div class="chart-rain-total" id="chartRainTotal" hidden>
      <span class="ext-title">&#128167; {t[total]}</span><span class="ext-value" id="chartRainTotalValue"></span>
    </div>
    <div class="chart-body" id="chartBody">
      <div class="chart-status" id="chartStatus">{t[loading]}</div>
      <svg id="chartSvg" viewBox="0 0 640 280" aria-hidden="true"></svg>
      <div class="chart-tooltip" id="chartTooltip">
        <div class="tt-time"></div>
        <div class="tt-value"></div>
      </div>
    </div>
  </div>
</div>

<script>
(function () {{
  // Device EUI and display timezone, injected server-side (JSON-encoded by
  // render_page() below) so the chart-fetch URLs and tick-label formatting
  // don't need a round trip back to the server to learn them.
  var DEVICE_EUI = {device_eui_json};
  var TZ_NAME = {tz_name_json};
  // The script's own text, translated server-side (see _i18n.py).
  var I18N = {i18n_json};
  // Logical SVG coordinate space for the chart; the viewBox uses these same
  // dimensions, so CSS can scale the rendered element to any size while the
  // math below stays in fixed units.
  var CHART_W = 640, CHART_H = 280;
  // Chart canvas padding, in chart-coordinate units, reserved for axis
  // labels around the plotted area.
  var MARGIN = {{ top: 16, right: 16, bottom: 28, left: 46 }};

  var overlay = document.getElementById('chartOverlay');
  var titleEl = document.getElementById('chartTitle');
  var statusEl = document.getElementById('chartStatus');
  var svg = document.getElementById('chartSvg');
  var tooltip = document.getElementById('chartTooltip');
  var rangeButtons = Array.prototype.slice.call(document.querySelectorAll('.range-btn'));
  var extremesEl = document.getElementById('chartExtremes');
  var minEl = document.getElementById('chartMin');
  var maxEl = document.getElementById('chartMax');
  var rainTotalEl = document.getElementById('chartRainTotal');
  var rainTotalValueEl = document.getElementById('chartRainTotalValue');
  // The two rain measurements (Rainfall (hourly), Rain (Last 24h)), whose
  // min/max always show exactly one decimal place — matching how their
  // dashboard tiles render them — rather than fmtNum()'s magnitude-based
  // rounding.
  var ONE_DECIMAL_MEASUREMENT_IDS = ['4113', '4213'];
  var zoomInBtn = document.getElementById('zoomIn');
  var zoomOutBtn = document.getElementById('zoomOut');
  var zoomLeftBtn = document.getElementById('zoomLeft');
  var zoomRightBtn = document.getElementById('zoomRight');
  var zoomResetBtn = document.getElementById('zoomReset');
  // Shortest window the chart can be zoomed in to, in ms: 30 minutes —
  // about six of SenseCAP's ~5-minute readings. Mirrors the native apps'
  // minimumZoomSpan.
  var MIN_ZOOM_MS = 30 * 60 * 1000;
  // How far (in chart-coordinate units) a mouse drag must travel before it
  // counts as drag-to-zoom rather than a click.
  var DRAG_THRESHOLD = 6;
  // Zoom factor per mouse-wheel notch: each notch shows 1/1.25 (in) or
  // 1.25x (out) as much time.
  var WHEEL_ZOOM_FACTOR = 1.25;
  // The last successfully loaded points ([epoch_ms, value] pairs, display
  // unit, ascending) and their unit, kept so zooming can redraw without a
  // re-fetch; null/'' when nothing is loaded.
  var chartPoints = null;
  var chartUnit = '';
  // Rain (Last 24h) only: weather_history.py's "cumulative" array — one
  // reset-safe running rain total (mm) per entry of chartPoints, in the
  // same order — so the rain between any two plotted points is the
  // difference of their entries (see _weather_readings.rain_trailing_totals).
  // null for every other chart, or if the response didn't include it.
  var chartCumulative = null;
  // The zoomed-in window as [startMs, endMs], or null when not zoomed (the
  // whole loaded range is shown). When set, always inside the data's span
  // and at least MIN_ZOOM_MS long (or the whole span, if shorter) —
  // setZoom() enforces both, and clears it rather than store a window
  // covering everything.
  var zoom = null;

  // Which measurement (or "air_quality") the open modal is currently
  // showing; null when the modal is closed.
  var currentMeasurementId = null;
  // Which history endpoint to fetch from for the current modal: 'weather'
  // (weather_history.py) or 'air-quality' (air_quality_history.py).
  var currentChartSource = 'weather';
  // Selected time-range preset for the open modal: '24h', '7d', or '30d'.
  var currentRange = '24h';
  // Monotonically-incrementing counter used to discard a chart-data fetch
  // response that arrives after a newer request has already superseded it
  // (e.g. the user clicks a different range button before the first one
  // finishes loading).
  var requestToken = 0;

  // Format a chart value for axis labels/tooltips: whole numbers once the
  // magnitude reaches 100+, otherwise one decimal place.
  function fmtNum(v) {{
    if (Math.abs(v) >= 100) return String(Math.round(v));
    return String(Math.round(v * 10) / 10);
  }}

  // Format is keyed off the *selected* range, not the actual data span — a
  // newly-provisioned device may only have a day of history yet even under
  // "1 Week"/"1 Month", and those should still read as dates, not times.
  function formatTick(ms, rangeKey) {{
    var d = new Date(ms);
    if (rangeKey === '24h') {{
      return d.toLocaleTimeString([], {{ hour: '2-digit', minute: '2-digit', hour12: false, timeZone: TZ_NAME }});
    }}
    if (rangeKey === '7d') {{
      return d.toLocaleDateString([], {{ weekday: 'short', month: 'short', day: 'numeric', timeZone: TZ_NAME }});
    }}
    return d.toLocaleDateString([], {{ month: 'short', day: 'numeric', timeZone: TZ_NAME }});
  }}

  // Format a hover-tooltip timestamp with both date and time, always in the
  // station's configured timezone.
  function formatTooltipTime(ms) {{
    return new Date(ms).toLocaleString([], {{
      month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: TZ_NAME
    }});
  }}

  // Catmull-Rom -> cubic Bezier, so the line passes through every point smoothly
  // instead of the jagged straight-segment default.
  // `pts` is an array of {{x, y}} chart-coordinate points, already sorted by x.
  // Returns an SVG path `d` attribute string.
  function smoothPath(pts) {{
    if (pts.length < 2) return '';
    if (pts.length === 2) {{
      return 'M' + pts[0].x + ',' + pts[0].y + ' L' + pts[1].x + ',' + pts[1].y;
    }}
    var d = 'M' + pts[0].x + ',' + pts[0].y;
    for (var i = 0; i < pts.length - 1; i++) {{
      var p0 = pts[i === 0 ? 0 : i - 1];
      var p1 = pts[i];
      var p2 = pts[i + 1];
      var p3 = pts[i + 2 < pts.length ? i + 2 : i + 1];
      var c1x = p1.x + (p2.x - p0.x) / 6;
      var c1y = p1.y + (p2.y - p0.y) / 6;
      var c2x = p2.x - (p3.x - p1.x) / 6;
      var c2y = p2.y - (p3.y - p1.y) / 6;
      d += ' C' + c1x + ',' + c1y + ' ' + c2x + ',' + c2y + ' ' + p2.x + ',' + p2.y;
    }}
    return d;
  }}

  // Binary search for the plotted point whose x-coordinate is closest to
  // `x` (the pointer's chart-space x position), used to snap the crosshair
  // to the nearest data point on hover. `px` is the array of {{x, y}} points
  // (sorted by x); returns its index.
  function nearestIndex(px, x) {{
    var lo = 0, hi = px.length - 1;
    while (lo < hi) {{
      var mid = (lo + hi) >> 1;
      if (px[mid].x < x) lo = mid + 1; else hi = mid;
    }}
    if (lo > 0 && Math.abs(px[lo - 1].x - x) < Math.abs(px[lo].x - x)) return lo - 1;
    return lo;
  }}

  // Build and inject the chart's SVG content (grid lines, axis labels,
  // smoothed line + filled area, and the invisible hit-area/crosshair/dot
  // used for hover interaction) for one set of history points.
  // `points` is the whole loaded array of [epoch_ms, value] pairs,
  // ascending by time — used for the Y-axis range, which stays put while
  // zooming; `visible` is the subset inside [xMin, xMax] (the zoom window,
  // or the whole data span), which is what's actually drawn — possibly
  // empty when zoomed into a gap; `unit` is the display unit string shown
  // in the hover tooltip.
  function renderChart(points, visible, xMin, xMax, unit) {{
    var innerW = CHART_W - MARGIN.left - MARGIN.right;
    var innerH = CHART_H - MARGIN.top - MARGIN.bottom;
    var yMin = Infinity, yMax = -Infinity;
    points.forEach(function (p) {{ if (p[1] < yMin) yMin = p[1]; if (p[1] > yMax) yMax = p[1]; }});
    if (yMin === yMax) {{ yMin -= 1; yMax += 1; }}
    var pad = (yMax - yMin) * 0.1;
    yMin -= pad; yMax += pad;
    var spanMs = xMax - xMin || 1;

    function xScale(t) {{ return MARGIN.left + ((t - xMin) / spanMs) * innerW; }}
    function yScale(v) {{ return MARGIN.top + innerH - ((v - yMin) / (yMax - yMin)) * innerH; }}

    var px = visible.map(function (p) {{ return {{ x: xScale(p[0]), y: yScale(p[1]), t: p[0], v: p[1] }}; }});

    var svgParts = [];
    for (var i = 0; i <= 3; i++) {{
      var frac = i / 3;
      var y = MARGIN.top + innerH * frac;
      var val = yMax - (yMax - yMin) * frac;
      svgParts.push('<line class="grid-line" x1="' + MARGIN.left + '" y1="' + y + '" x2="' + (CHART_W - MARGIN.right) + '" y2="' + y + '"/>');
      svgParts.push('<text class="axis-label" x="' + (MARGIN.left - 8) + '" y="' + (y + 3) + '" text-anchor="end">' + fmtNum(val) + '</text>');
    }}
    svgParts.push('<line class="baseline" x1="' + MARGIN.left + '" y1="' + (MARGIN.top + innerH) + '" x2="' + (CHART_W - MARGIN.right) + '" y2="' + (MARGIN.top + innerH) + '"/>');

    // A newly-provisioned device may have far less history than the selected
    // range covers (e.g. one day of data under "1 Month") — skip a tick whose
    // label repeats the previous one rather than printing the same date/time
    // several times in a row.
    var tickCount = Math.min(5, Math.max(visible.length, 2));
    var lastLabel = null;
    for (var t = 0; t < tickCount; t++) {{
      var frac2 = tickCount === 1 ? 0 : t / (tickCount - 1);
      var tickMs = xMin + spanMs * frac2;
      var label = formatTick(tickMs, tickFormatKey());
      if (label === lastLabel) continue;
      lastLabel = label;
      var tx = xScale(tickMs);
      var anchor = t === 0 ? 'start' : (t === tickCount - 1 ? 'end' : 'middle');
      svgParts.push('<text class="axis-label" x="' + tx + '" y="' + (CHART_H - 8) + '" text-anchor="' + anchor + '">' + label + '</text>');
    }}

    if (px.length > 0) {{
      var linePath = smoothPath(px);
      var last = px[px.length - 1], first = px[0];
      var areaPath = linePath + ' L' + last.x + ',' + (MARGIN.top + innerH) + ' L' + first.x + ',' + (MARGIN.top + innerH) + ' Z';
      svgParts.push('<path class="chart-area" d="' + areaPath + '"/>');
      svgParts.push('<path class="chart-line" d="' + linePath + '"/>');
    }}
    svgParts.push('<rect class="zoom-selection" id="zoomSelection" x="0" y="' + MARGIN.top + '" width="0" height="' + innerH + '"/>');
    svgParts.push('<line class="crosshair-line" id="crosshair" x1="0" y1="' + MARGIN.top + '" x2="0" y2="' + (MARGIN.top + innerH) + '"/>');
    svgParts.push('<circle class="hover-dot" id="hoverDot" r="4"/>');
    svgParts.push('<rect class="hit-area" id="hitArea" x="' + MARGIN.left + '" y="' + MARGIN.top + '" width="' + innerW + '" height="' + innerH + '"/>');

    svg.innerHTML = svgParts.join('');

    var crosshair = document.getElementById('crosshair');
    var hoverDot = document.getElementById('hoverDot');
    var hitArea = document.getElementById('hitArea');

    // Pointer-move handler over the invisible hit-area: finds the nearest
    // plotted point, moves the crosshair/dot to it, and positions+fills the
    // floating tooltip. Handles both mouse (evt.clientX) and touch
    // (evt.touches[0].clientX) input.
    var zoomSelection = document.getElementById('zoomSelection');
    // Chart-coordinate X where a mouse drag-to-zoom started, or null when
    // no drag is in progress.
    var dragStartX = null;

    // Converts a pointer event's clientX to chart-coordinate X.
    function chartX(evt) {{
      var rect = svg.getBoundingClientRect();
      var clientX = evt.touches ? evt.touches[0].clientX : evt.clientX;
      return (clientX - rect.left) * (CHART_W / rect.width);
    }}
    // Converts a chart-coordinate X (clamped into the plot area) to the
    // epoch-ms time it represents in the current [xMin, xMax] window.
    function timeAt(x) {{
      var frac = Math.min(1, Math.max(0, (x - MARGIN.left) / innerW));
      return xMin + spanMs * frac;
    }}

    function onMove(evt) {{
      var x = chartX(evt);
      if (dragStartX !== null && Math.abs(x - dragStartX) >= DRAG_THRESHOLD) {{
        // Dragging out a zoom selection: show it instead of the crosshair.
        var lo = Math.max(MARGIN.left, Math.min(dragStartX, x));
        var hi = Math.min(MARGIN.left + innerW, Math.max(dragStartX, x));
        zoomSelection.setAttribute('x', lo);
        zoomSelection.setAttribute('width', Math.max(0, hi - lo));
        onLeave();
        return;
      }}
      if (px.length === 0) return;
      var rect = svg.getBoundingClientRect();
      var idx = nearestIndex(px, x);
      var pt = px[idx];
      crosshair.setAttribute('x1', pt.x); crosshair.setAttribute('x2', pt.x);
      crosshair.style.opacity = 1;
      hoverDot.setAttribute('cx', pt.x); hoverDot.setAttribute('cy', pt.y);
      hoverDot.style.opacity = 1;
      var scale = rect.width / CHART_W;
      tooltip.style.left = (pt.x * scale) + 'px';
      tooltip.style.top = (pt.y * scale) + 'px';
      tooltip.querySelector('.tt-time').textContent = formatTooltipTime(pt.t);
      tooltip.querySelector('.tt-value').textContent = fmtNum(pt.v) + (unit ? ' ' + unit : '');
      tooltip.style.display = 'block';
    }}
    // Pointer-leave handler: hides the crosshair, dot, and tooltip.
    function onLeave() {{
      crosshair.style.opacity = 0;
      hoverDot.style.opacity = 0;
      tooltip.style.display = 'none';
    }}
    hitArea.addEventListener('pointermove', onMove);
    hitArea.addEventListener('pointerleave', function () {{ if (dragStartX === null) onLeave(); }});

    // Mouse drag-to-zoom (touch keeps drag-to-inspect; touch users zoom
    // with the buttons): press starts a selection, release zooms to it if
    // the pointer travelled at least DRAG_THRESHOLD, else it was a click.
    hitArea.addEventListener('pointerdown', function (evt) {{
      if (evt.pointerType !== 'mouse' || evt.button !== 0) return;
      dragStartX = chartX(evt);
      hitArea.setPointerCapture(evt.pointerId);
      evt.preventDefault();
    }});
    hitArea.addEventListener('pointerup', function (evt) {{
      if (dragStartX === null) return;
      var startX = dragStartX;
      dragStartX = null;
      zoomSelection.setAttribute('width', 0);
      var endX = chartX(evt);
      if (Math.abs(endX - startX) < DRAG_THRESHOLD) return;
      var t1 = timeAt(Math.min(startX, endX)), t2 = timeAt(Math.max(startX, endX));
      setZoom((t1 + t2) / 2, t2 - t1);
    }});

    // Mouse wheel zooms around the time under the pointer (keeping it in
    // place on screen); Shift+wheel scrolls sideways while zoomed (10% of
    // the visible span per notch).
    hitArea.addEventListener('wheel', function (evt) {{
      evt.preventDefault();
      var notches = -(evt.deltaY || 0) / 100;
      if (evt.shiftKey) {{
        if (zoom) setZoom(xMin + spanMs / 2 - spanMs * 0.1 * notches, spanMs);
        return;
      }}
      var pointerT = timeAt(chartX(evt));
      var newSpan = spanMs / Math.pow(WHEEL_ZOOM_FACTOR, notches);
      var newStart = pointerT - newSpan * ((pointerT - xMin) / spanMs);
      setZoom(newStart + newSpan / 2, newSpan);
    }}, {{ passive: false }});
  }}

  // The loaded data's time span as [startMs, endMs] — first point to last,
  // never narrower than one minute (so a single point still gets a usable
  // axis). Only meaningful while chartPoints is non-empty.
  function dataDomain() {{
    var start = chartPoints[0][0], end = chartPoints[chartPoints.length - 1][0];
    return [start, Math.max(end, start + 60 * 1000)];
  }}

  // The window currently drawn: the zoom window, or the whole data span.
  function drawnDomain() {{ return zoom || dataDomain(); }}

  // Which formatTick() style the x-axis uses: un-zoomed, the *selected*
  // range (a new station may only have a day of data even under "1 Week",
  // which should still read as dates); zoomed, whichever fits the zoom
  // window, so zooming deep into a month shows times of day.
  function tickFormatKey() {{
    if (!zoom) return currentRange;
    var span = zoom[1] - zoom[0];
    if (span <= 36 * 3600 * 1000) return '24h';
    if (span <= 10 * 24 * 3600 * 1000) return '7d';
    return '30d';
  }}

  // Zoom to a window of `requestedSpan` ms centred on `center` (epoch ms),
  // shifted to stay inside the data and clamped to [MIN_ZOOM_MS (or the
  // whole span, if shorter), the whole span]; reaching the whole span
  // un-zooms. Then redraws.
  function setZoom(center, requestedSpan) {{
    if (!chartPoints || chartPoints.length === 0) return;
    var d = dataDomain(), full = d[1] - d[0];
    var span = Math.min(full, Math.max(requestedSpan, Math.min(MIN_ZOOM_MS, full)));
    if (span >= full) {{
      zoom = null;
    }} else {{
      var start = Math.min(Math.max(center - span / 2, d[0]), d[1] - span);
      zoom = [start, start + span];
    }}
    drawChart();
  }}

  // Redraw the loaded points for the current zoom: the min/max row (from
  // the visible points only, so it follows the zoom), the chart, and the
  // zoom buttons' enabled state.
  function drawChart() {{
    var d = drawnDomain();
    var visible = chartPoints.filter(function (p) {{ return p[0] >= d[0] && p[0] <= d[1]; }});
    showExtremes(visible, chartUnit);
    showRainTotal(d);
    tooltip.style.display = 'none';
    renderChart(chartPoints, visible, d[0], d[1], chartUnit);
    var span = d[1] - d[0];
    zoomInBtn.disabled = span <= MIN_ZOOM_MS;
    zoomOutBtn.disabled = zoomLeftBtn.disabled = zoomRightBtn.disabled = zoomResetBtn.disabled = !zoom;
  }}

  // Rain (Last 24h) only: fill in and show the "Total for period shown"
  // row — the rain that fell between the first and last plotted points
  // inside `domain` ([startMs, endMs], the zoom window or the whole
  // range), i.e. chartCumulative's difference across them. That's the
  // same figure _weather_readings.rolling_rain_total_mm() gives over those
  // raw readings, so it follows every zoom/scroll; a dash if no point is
  // in view. Hidden (and nothing computed) for every other chart.
  function showRainTotal(domain) {{
    if (!chartCumulative || chartCumulative.length !== chartPoints.length) {{
      rainTotalEl.hidden = true;
      return;
    }}
    var first = -1, last = -1;
    for (var i = 0; i < chartPoints.length; i++) {{
      if (chartPoints[i][0] < domain[0] || chartPoints[i][0] > domain[1]) continue;
      if (first === -1) first = i;
      last = i;
    }}
    rainTotalValueEl.textContent = first === -1
      ? '\u2014'
      : Math.max(0, chartCumulative[last] - chartCumulative[first]).toFixed(1) + (chartUnit ? ' ' + chartUnit : '');
    rainTotalEl.hidden = false;
  }}

  // Fill in and show the min/max row above the chart for the points
  // currently on screen. `points` is the visible subset of the
  // [epoch_ms, value] array renderChart() draws (possibly empty) (already in the display unit, and for Rain
  // (Last 24h) already the trailing-24h series), so these are the true
  // extremes of the plotted line — taken before renderChart()'s own 10%
  // axis padding. `unit` is the display unit string ('' for none).
  function showExtremes(points, unit) {{
    if (points.length === 0) {{
      // Zoomed into a gap in the data: keep the row (and its zoom
      // buttons) but show a dash rather than stale numbers.
      minEl.textContent = maxEl.textContent = '\u2014';
      extremesEl.hidden = false;
      return;
    }}
    var lo = Infinity, hi = -Infinity;
    points.forEach(function (p) {{ if (p[1] < lo) lo = p[1]; if (p[1] > hi) hi = p[1]; }});
    var oneDecimal = currentChartSource === 'weather' &&
      ONE_DECIMAL_MEASUREMENT_IDS.indexOf(currentMeasurementId) !== -1;
    function fmt(v) {{ return (oneDecimal ? v.toFixed(1) : fmtNum(v)) + (unit ? ' ' + unit : ''); }}
    minEl.textContent = fmt(lo);
    maxEl.textContent = fmt(hi);
    extremesEl.hidden = false;
  }}

  // Sync each range button's "active"/aria-selected state with `currentRange`.
  function updateRangeButtons() {{
    rangeButtons.forEach(function (btn) {{
      var active = btn.dataset.range === currentRange;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    }});
  }}

  // Fetch history points for the currently-open modal (currentMeasurementId
  // / currentChartSource / currentRange) and render them, or show a status
  // message on empty/failed results. Uses `requestToken` to ignore a stale
  // response if the user changes the range again before this fetch resolves.
  function loadChart() {{
    var token = ++requestToken;
    var hadData = svg.dataset.hasData === '1';
    svg.style.opacity = hadData ? '0.35' : '0';
    statusEl.hidden = false;
    statusEl.textContent = I18N.loading;

    var url = currentChartSource === 'air-quality'
      ? 'air_quality_history.py?device_eui=' + encodeURIComponent(DEVICE_EUI) + '&range=' + encodeURIComponent(currentRange)
      : 'weather_history.py?device_eui=' + encodeURIComponent(DEVICE_EUI) +
        '&measurement_id=' + encodeURIComponent(currentMeasurementId) +
        '&range=' + encodeURIComponent(currentRange);

    fetch(url).then(function (res) {{
      return res.json().then(function (json) {{ return {{ ok: res.ok, json: json }}; }});
    }}).then(function (result) {{
      if (token !== requestToken) return; // a newer request superseded this one
      if (!result.ok || result.json.error) {{
        throw new Error(result.json.error || I18N.requestFailed);
      }}
      var points = result.json.points || [];
      if (points.length === 0) {{
        extremesEl.hidden = true;
        rainTotalEl.hidden = true;
        statusEl.hidden = false;
        statusEl.textContent = I18N.noData;
        svg.style.opacity = '0';
        svg.dataset.hasData = '';
        return;
      }}
      statusEl.hidden = true;
      svg.dataset.hasData = '1';
      svg.style.opacity = '1';
      chartPoints = points;
      chartUnit = result.json.unit || '';
      chartCumulative = currentChartSource === 'weather' && currentMeasurementId === '4213'
        ? (result.json.cumulative || null) : null;
      zoom = null; // a new range never opens zoomed into the previous one's window
      drawChart();
    }}).catch(function (err) {{
      if (token !== requestToken) return;
      extremesEl.hidden = true;
      rainTotalEl.hidden = true;
      statusEl.hidden = false;
      statusEl.textContent = I18N.loadFailed.replace('{{0}}', err.message);
      svg.style.opacity = '0';
      svg.dataset.hasData = '';
    }});
  }}

  // Open the history-chart modal for one tile: sets the modal state
  // (measurement id, chart source, reset to the default "24h" range),
  // shows the overlay, wires up Escape-to-close, and kicks off the first
  // chart-data fetch.
  function openChart(measurementId, label, chartSource) {{
    currentMeasurementId = measurementId;
    currentChartSource = chartSource || 'weather';
    currentRange = '24h';
    extremesEl.hidden = true;
    rainTotalEl.hidden = true;
    zoom = null;
    titleEl.textContent = label;
    updateRangeButtons();
    overlay.hidden = false;
    document.addEventListener('keydown', onKeydown);
    loadChart();
  }}

  // Hide the modal overlay and remove the Escape-key listener registered by
  // openChart().
  function closeChart() {{
    overlay.hidden = true;
    document.removeEventListener('keydown', onKeydown);
  }}

  // Escape-key handler registered while the modal is open; closes it.
  function onKeydown(evt) {{
    if (evt.key === 'Escape') closeChart();
  }}

  document.querySelectorAll('.tile[data-measurement-id]').forEach(function (tile) {{
    tile.addEventListener('click', function () {{
      openChart(tile.dataset.measurementId, tile.dataset.label, tile.dataset.chartSource);
    }});
    tile.addEventListener('keydown', function (evt) {{
      if (evt.key === 'Enter' || evt.key === ' ') {{
        evt.preventDefault();
        openChart(tile.dataset.measurementId, tile.dataset.label, tile.dataset.chartSource);
      }}
    }});
  }});
  document.getElementById('chartClose').addEventListener('click', closeChart);
  overlay.addEventListener('click', function (evt) {{
    if (evt.target === overlay) closeChart();
  }});
  // Zoom buttons: in halves the visible span, out doubles it, the arrows
  // scroll by half a screen, Reset shows the whole range again.
  zoomInBtn.addEventListener('click', function () {{
    var d = drawnDomain(); setZoom((d[0] + d[1]) / 2, (d[1] - d[0]) / 2);
  }});
  zoomOutBtn.addEventListener('click', function () {{
    var d = drawnDomain(); setZoom((d[0] + d[1]) / 2, (d[1] - d[0]) * 2);
  }});
  zoomLeftBtn.addEventListener('click', function () {{
    var d = drawnDomain(), span = d[1] - d[0]; setZoom((d[0] + d[1]) / 2 - span / 2, span);
  }});
  zoomRightBtn.addEventListener('click', function () {{
    var d = drawnDomain(), span = d[1] - d[0]; setZoom((d[0] + d[1]) / 2 + span / 2, span);
  }});
  zoomResetBtn.addEventListener('click', function () {{ zoom = null; drawChart(); }});

  rangeButtons.forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      if (btn.dataset.range === currentRange) return;
      currentRange = btn.dataset.range;
      updateRangeButtons();
      loadChart();
    }});
  }});

  // Unit picker (see render_units_row()): picking a new option sets that
  // category's cookie (read back by _unit_preferences.py on every request,
  // both here and on current_weather_txt.py/weather_history.py) and
  // reloads so every already-rendered value picks it up — this page has
  // no client-side re-formatting logic of its own for tile values.
  document.querySelectorAll('.unit-row select[data-unit-cookie]').forEach(function (select) {{
    select.addEventListener('change', function () {{
      var oneYear = 365 * 24 * 3600;
      document.cookie = select.dataset.unitCookie + '=' + encodeURIComponent(select.value) + ';path=/;max-age=' + oneYear + ';SameSite=Lax';
      location.reload();
    }});
  }});
}})();
</script>
</body>
</html>
"""


def render_extremes_line(low, high):
    """Render a tile's "↓ low  ↑ high" line for the last 24 hours.

    Args:
        low: the already-formatted 24-hour low (e.g. "36.1 °F").
        high: the already-formatted 24-hour high.

    Returns:
        An HTML `<div class="tile-extremes">` string, with both values
        escaped and a title/aria-label spelling out what they are.
    """
    low, high = html.escape(low), html.escape(high)
    label = html.escape(i18n.tf("24-hour low {0}, high {1}", low, high))
    return (
        f'<div class="tile-extremes" title="{label}" aria-label="{label}">'
        f"&darr; {low}&nbsp;&nbsp; &uarr; {high}</div>"
    )


# Arrow shown for each trend direction ("rising"/"falling"/"steady") — see
# `_weather_readings.trend_direction`.
TREND_ARROWS = {"rising": "\u2197", "falling": "\u2198", "steady": "\u2192"}


def render_trend_line(direction, text):
    """Render a tile's 3-hour trend line, e.g. "↗ +1.2 hPa in 3h".

    Args:
        direction: "rising", "falling", or "steady".
        text: the already-formatted change (see `_weather_readings.format_trend`).

    Returns:
        An HTML `<div class="tile-trend">` string with a spelled-out
        title/aria-label.
    """
    text = html.escape(text)
    label = html.escape(i18n.tf("{0}, {1}", i18n.t(direction.capitalize()), text))
    return (
        f'<div class="tile-trend" title="{label}" aria-label="{label}">'
        f"{TREND_ARROWS.get(direction, '')} {text}</div>"
    )


def render_station_warnings(warnings, now_ms, since_text):
    """Render the station-warning banner.

    Args:
        warnings: the list from `_station_status.station_warnings`.
        now_ms: the current epoch ms.
        since_text: the newest reading's time, formatted for the page (used
            by the "no new readings" warning).

    Returns:
        An HTML `<div class="station-warning" role="status">` with one
        paragraph per warning, or "" when there are none.
    """
    if not warnings:
        return ""
    lines = "".join(
        f"<p>&#9888; {html.escape(warning_message(w, now_ms, since_text))}</p>" for w in warnings
    )
    return f'<div class="station-warning" role="status">{lines}</div>'


def render_tile(r):
    """Render one clickable stat tile for a SenseCAP reading.

    Args:
        r: a reading dict as produced by
            `_weather_readings.fetch_current_readings` (keys:
            measurement_id, label, unit, value, display, time), plus an
            optional "extremes_display" (low, high) pair of formatted
            strings added by `main()` — when present, a 24-hour low/high
            line is shown under the value — an optional "trend_display"
            (direction, text) pair for the 3-hour trend line, and an
            optional "feels_like_display" string for the feels-like line.

    Returns:
        An HTML `<div class="tile" ...>` string. Wind Direction
        (measurement_id "4104") gets a rotated compass-needle icon plus a
        compass-point sub-label; UV Index ("4190") gets a risk-tier badge;
        every other measurement renders with a plain icon/label/value. The
        tile carries `data-measurement-id`/`data-label` attributes the
        page's JS reads to open the matching history-chart modal on click.
    """
    icon_key = ICON_KEYS.get(r["measurement_id"], "circle")
    label = html.escape(r["label"])
    measurement_id = r["measurement_id"]

    if measurement_id == "4104":  # Wind Direction: rotate the compass needle
        compass = degrees_to_compass(r["value"])
        icon = render_icon(icon_key, rotation=as_float(r["value"]))
        sub = f'<div class="tile-sub">{html.escape(i18n.t(compass))}</div>' if compass else ""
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

    extremes_display = r.get("extremes_display")
    extremes = render_extremes_line(*extremes_display) if extremes_display else ""
    trend_display = r.get("trend_display")
    trend = render_trend_line(*trend_display) if trend_display else ""
    feels_like_display = r.get("feels_like_display")
    feels = (
        f'<div class="tile-feels">{html.escape(i18n.tf("Feels like {0}", feels_like_display))}</div>' if feels_like_display else ""
    )

    return (
        f'<div class="tile" role="button" tabindex="0" '
        f'data-measurement-id="{html.escape(measurement_id)}" data-label="{label}">'
        f'<div class="tile-icon">{icon}</div>'
        f'<div class="tile-label">{label}</div>'
        f'<div class="tile-value">{value}</div>'
        f"{extremes}{trend}{feels}{extra}{sub}"
        "</div>"
    )


def render_air_quality_tile(lat, lon):
    """Clickable like the SenseCAP tiles (opens the same history-chart modal),
    but backed by air_quality_history.py instead of weather_history.py —
    `data-chart-source="air-quality"` tells the JS which endpoint to use;
    `data-measurement-id` doesn't need to be a real SenseCAP id here, it's
    just an opaque key the JS uses to remember which tile is open. Returns
    "" (no tile at all) if the station has no position on file with SenseCAP
    or Open-Meteo can't be reached — a single missing tile is low-friction
    enough not to need its own error message, especially since the forecast
    section below already demonstrates what an external-source outage looks
    like on this page.

    Args:
        lat: station latitude, decimal degrees, or None if unknown.
        lon: station longitude, decimal degrees, or None if unknown.

    Returns:
        An HTML `<div class="tile" ...>` string for the Air Quality tile, or
        "" if `lat`/`lon` is None or the Open-Meteo fetch fails for any
        reason.
    """
    if lat is None or lon is None:
        return ""
    try:
        aq = get_air_quality(lat, lon)
    except Exception:
        return ""

    icon = render_icon("particles")
    value = html.escape(str(aq["aqi"]))
    severity, label = aqi_tier(aq["aqi"])
    badge = f'<span class="badge {severity}">{html.escape(label)}</span>'
    air_quality = html.escape(i18n.t("Air Quality"))
    sub = f'<div class="tile-sub">PM2.5 {aq["pm2_5"]:g} µg/m³</div>' if aq.get("pm2_5") is not None else ""
    # 24-hour AQI low/high — optional: a failed history fetch just leaves
    # the line off rather than dropping the tile.
    extremes = ""
    try:
        aqi_values = [aqi for _, aqi in get_air_quality_history(lat, lon, "24h")["points"]]
        if aqi_values:
            extremes = render_extremes_line(str(round(min(aqi_values))), str(round(max(aqi_values))))
    except Exception:
        pass

    return (
        '<div class="tile" role="button" tabindex="0" '
        f'data-measurement-id="air_quality" data-label="{air_quality}" data-chart-source="air-quality">'
        f'<div class="tile-icon">{icon}</div>'
        f'<div class="tile-label">{air_quality}</div>'
        f'<div class="tile-value">{value}</div>'
        f"{extremes}{badge}{sub}"
        "</div>"
    )


def _nws_time_to_epoch_ms(iso_time):
    """Parse an NWS forecast period's ISO-8601 startTime to epoch milliseconds.

    Args:
        iso_time: ISO-8601 timestamp string as returned by NWS, or anything
            that fails to parse (None, malformed string) — handled
            gracefully.

    Returns:
        Epoch time in whole milliseconds (int), or None if `iso_time`
        couldn't be parsed.
    """
    try:
        return round(datetime.datetime.fromisoformat(iso_time).timestamp() * 1000)
    except (TypeError, ValueError):
        return None


def _nws_time_to_local_date(iso_time, tz_name):
    """Convert an NWS forecast period's ISO-8601 startTime to a local calendar date.

    Args:
        iso_time: ISO-8601 timestamp string as returned by NWS, or anything
            that fails to parse (None, malformed string) — handled
            gracefully.
        tz_name: IANA timezone name to convert into before taking the date;
            if invalid/unknown, the UTC-equivalent date from the unconverted
            timestamp is used instead (no hard failure).

    Returns:
        An "YYYY-MM-DD" date string, or None if `iso_time` couldn't be
        parsed.
    """
    try:
        dt = datetime.datetime.fromisoformat(iso_time)
    except (TypeError, ValueError):
        return None
    try:
        dt = dt.astimezone(ZoneInfo(tz_name))
    except Exception:
        pass
    return dt.date().isoformat()


def _wind_text(entry):
    """Combine an hourly/daily forecast entry's wind direction and speed into one label.

    Args:
        entry: an hourly or daily forecast entry (as produced by
            `_forecast.get_hourly_forecast`/`get_daily_forecast`) with
            "wind_speed"/"wind_direction" keys.

    Returns:
        "<direction> <speed>" (e.g. "NW 10 mph"), or just the speed alone if
        no direction was reported. Caller is expected to have already
        checked `entry["wind_speed"]` is truthy.
    """
    direction = i18n.t(entry.get("wind_direction") or "")  # compass points are translated, e.g. "NW" -> "NO"
    return f'{direction} {entry["wind_speed"]}'.strip()


def render_hour_card(h, tz_name, aqi_hourly):
    """Render one card in the 24-hour forecast strip.

    Args:
        h: one hourly-forecast entry as produced by
            `_forecast.get_hourly_forecast` (keys: time, temperature, unit,
            icon_key, short_forecast, pop, wind_speed, wind_direction, wind_gust).
        tz_name: IANA timezone name used to format the card's time label via
            `_forecast.format_hour_label`.
        aqi_hourly: {epoch_hour_ms: aqi} dict (the "hourly" half of
            `_air_quality.get_air_quality_forecast`'s result) used to find
            and display the nearest-hour AQI reading for this period, if
            any is close enough (see `_air_quality.nearest_hourly_aqi`).

    Returns:
        An HTML `<div class="hour-card">` string.
    """
    time_label = html.escape(format_hour_label(h["time"], tz_name))
    icon = render_icon(h["icon_key"], size=24)
    temp = html.escape(f'{h["temperature"]}°{h["unit"]}') if h["temperature"] is not None else "—"
    pop = f'<div class="h-pop">{h["pop"]}%</div>' if h["pop"] else ""
    wind = f'<div class="h-wind">{html.escape(_wind_text(h))}</div>' if h.get("wind_speed") else ""
    gust = f'<div class="h-gust">{html.escape(i18n.tf("G {0}", h["wind_gust"]))}</div>' if h.get("wind_gust") else ""

    aqi = None
    epoch_ms = _nws_time_to_epoch_ms(h["time"])
    if epoch_ms is not None:
        aqi = nearest_hourly_aqi(aqi_hourly, epoch_ms)
    aqi_html = f'<div class="h-aqi" style="color: var(--{aqi_tier(aqi)[0]})">{html.escape(i18n.tf("AQI {0}", aqi))}</div>' if aqi is not None else ""

    return (
        '<div class="hour-card">'
        f'<div class="h-time">{time_label}</div>'
        f'<div class="h-icon">{icon}</div>'
        f'<div class="h-temp">{temp}</div>'
        f"{wind}{gust}{pop}{aqi_html}"
        "</div>"
    )


def render_day_card(d, tz_name, aqi_daily):
    """Render one card in the 7-day forecast grid.

    Args:
        d: one daily-forecast entry as produced by
            `_forecast.get_daily_forecast` (keys: date, high, low, unit,
            icon_key, short_forecast, wind_speed, wind_direction, wind_gust).
        tz_name: IANA timezone name used both to format the card's day label
            via `_forecast.format_day_label` and to bucket `aqi_daily`
            lookups by local calendar date.
        aqi_daily: {"YYYY-MM-DD": max_aqi} dict (the "daily" half of
            `_air_quality.get_air_quality_forecast`'s result) used to show
            that date's max AQI badge, if Open-Meteo's forecast horizon
            covers it.

    Returns:
        An HTML `<div class="day-card">` string.
    """
    day_label = html.escape(format_day_label(d["date"], tz_name))
    icon = render_icon(d["icon_key"], size=30)
    # Unit letter shown on "hi" only (not "lo" too) — one scale for the
    # pair reads clearly without repeating it, the same convention most
    # weather apps use. Needed now (unlike before per-user unit selection
    # existed) since this isn't always Fahrenheit anymore.
    hi = f'{d["high"]}°{d["unit"]}' if d["high"] is not None else "—"
    lo = f'{d["low"]}°' if d["low"] is not None else "—"
    desc = html.escape(d["short_forecast"])
    wind = f'<div class="d-wind">{html.escape(_wind_text(d))}</div>' if d.get("wind_speed") else ""
    gust = f'<div class="d-gust">{html.escape(i18n.tf("Gusts {0}", d["wind_gust"]))}</div>' if d.get("wind_gust") else ""

    aqi_html = ""
    local_date = _nws_time_to_local_date(d["date"], tz_name)
    aqi = aqi_daily.get(local_date) if local_date else None
    if aqi is not None:
        severity, _ = aqi_tier(aqi)
        aqi_html = f'<span class="badge {severity}">{html.escape(i18n.tf("AQI {0}", aqi))}</span>'

    return (
        '<div class="day-card">'
        f'<div class="d-name">{day_label}</div>'
        f'<div class="d-icon">{icon}</div>'
        f'<div class="d-temps"><span class="hi">{hi}</span><span class="lo">{lo}</span></div>'
        f"{wind}{gust}{aqi_html}"
        f'<div class="d-desc">{desc}</div>'
        "</div>"
    )


def render_forecast_section(lat, lon, tz_name, units, position_error=None):
    """Never raises — a forecast problem (no device position on file, NWS
    down, etc.) degrades to an inline message rather than breaking the
    whole page.

    Args:
        lat: station latitude, decimal degrees, or None if unknown.
        lon: station longitude, decimal degrees, or None if unknown.
        tz_name: IANA timezone name used to format forecast card labels and
            bucket the AQI-forecast daily lookup.
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`), forwarded to
            `get_hourly_forecast`/`get_daily_forecast` so the forecast's
            temperature/wind figures match the SenseCAP tiles' units.
        position_error: human-readable reason the position lookup failed
            (from `_device_position.get_device_position`'s ApiError), shown
            in the fallback message when `lat`/`lon` is None; ignored
            otherwise. Defaults to None.

    Returns:
        An HTML string: either the full `<div class="forecast-section">`
        with hourly-row and daily-grid cards, or a
        `<div class="forecast-section"><p class="forecast-error">...` with
        an explanatory message if the position is unknown or the NWS
        fetch(es) failed.
    """
    if lat is None or lon is None:
        message = position_error or i18n.t("No device position available.")
        return ('<div class="forecast-section"><p class="forecast-error">'
                f'{html.escape(i18n.tf("Forecast unavailable: {0}", message))}</p></div>')
    try:
        hourly = get_hourly_forecast(lat, lon, units, hours=24)
        daily = get_daily_forecast(lat, lon, units, days=7)
    except common.ApiError as exc:
        message = exc.message
    except Exception as exc:  # pragma: no cover - defensive fallback
        message = i18n.tf("Unexpected error: {0}", exc)
    else:
        # AQI forecast has its own, separate failure mode (Open-Meteo down,
        # or its shorter ~4-5 day horizon not covering every period here) —
        # never let that take down the NWS weather forecast; just omit the
        # AQI line/badge on whichever cards it doesn't cover.
        try:
            aqi_forecast = get_air_quality_forecast(lat, lon, tz_name)
        except Exception:
            aqi_forecast = {"hourly": {}, "daily": {}}

        parts = ['<div class="forecast-section">']
        parts.append(f"<h2>{html.escape(i18n.t('24-Hour Forecast'))}</h2>")
        parts.append('<div class="hourly-row">')
        parts.extend(render_hour_card(h, tz_name, aqi_forecast["hourly"]) for h in hourly)
        parts.append("</div>")
        parts.append(f"<h2>{html.escape(i18n.t('7-Day Forecast'))}</h2>")
        parts.append('<div class="daily-grid">')
        parts.extend(render_day_card(d, tz_name, aqi_forecast["daily"]) for d in daily)
        parts.append("</div>")
        parts.append("</div>")
        return "\n".join(parts)

    return f'<div class="forecast-section"><p class="forecast-error">Forecast unavailable: {html.escape(message)}</p></div>'


def render_units_row(units):
    """Render the Temperature/Pressure/Wind Speed unit picker shown under the page title.

    Args:
        units: dict of category -> currently-selected unit string (see
            `_unit_preferences.current_units()`), used to mark each
            `<select>`'s current choice.

    Returns:
        An HTML `<div class="unit-row">` string with one `<select>` per
        category. Picking a new option is handled by PAGE_TEMPLATE's own
        script (a `data-unit-cookie`-driven change listener, not an inline
        handler here) — it sets that category's cookie and reloads the
        page; `_unit_preferences.py` reads it back on every subsequent
        request, on this page and current_weather_txt.py/weather_history.py
        alike.
    """

    def render_options(choices, current):
        # Sorted case-insensitively by label (not the literal order `choices`
        # is written in above) so each <select>'s rows read alphabetically —
        # plain `sorted()` would sort by raw character code instead, where
        # every uppercase letter sorts before every lowercase one, so e.g.
        # "Knots" would wrongly land before "hPa"/"m/s".
        ordered = sorted(choices, key=lambda choice: choice[1].casefold())
        return "".join(
            f'<option value="{html.escape(value)}"{" selected" if value == current else ""}>{html.escape(label)}</option>'
            for value, label in ordered
        )

    def render_select(cookie_name, choices, current):
        options = render_options(choices, current)
        return f'<select data-unit-cookie="{cookie_name}">{options}</select>'

    temperature = render_select(
        "unit_temperature", [("celsius", i18n.t("Celsius (°C)")), ("fahrenheit", i18n.t("Fahrenheit (°F)"))], units["temperature"]
    )
    pressure = render_select(
        "unit_pressure", [("inHg", "inHg"), ("mmHg", "mmHg"), ("hPa", "hPa")], units["pressure"]
    )
    speed = render_select(
        "unit_speed",
        [
            ("metersPerSecond", "m/s"), ("knots", i18n.t("Knots")), ("mph", "mph"), ("kph", "km/h"),
            ("smootsPerFortnight", i18n.t("Smoots/Fortnight (s/f)")),
        ],
        units["speed"],
    )
    return (
        '<div class="unit-row">'
        f"<label>{html.escape(i18n.t('Temperature'))} {temperature}</label>"
        f"<label>{html.escape(i18n.t('Pressure'))} {pressure}</label>"
        f"<label>{html.escape(i18n.t('Wind Speed'))} {speed}</label>"
        "</div>"
    )


def _template_text():
    """The chart dialog's static text in PAGE_TEMPLATE, translated and
    HTML-escaped, keyed by the `{t[...]}` names the template uses.

    Returns:
        A dict of short key -> escaped text in the visitor's language.
    """
    english = {
        "close": "Close", "time_range": "Time range", "h24": "24 Hours", "week": "1 Week", "month": "1 Month",
        "min": "Min", "max": "Max", "zoom": "Zoom", "earlier": "Scroll earlier", "later": "Scroll later",
        "zoom_out": "Zoom out", "zoom_in": "Zoom in", "zoom_in_drag": "Zoom in (or drag across the chart)",
        "whole_range": "Show the whole range", "reset": "Reset", "total": "Total for period shown",
        "loading": "Loading…",
    }
    return {key: html.escape(i18n.t(text)) for key, text in english.items()}


def render_page(
    readings, tz_name="UTC", device_eui="", forecast_html="", air_quality_html="", error=None, device_name=None, units=None,
    warnings_html="", cards_html="", alerts_html="",
):
    """Render the full HTML dashboard page.

    Args:
        readings: list of reading dicts (see `render_tile`) to show as
            tiles; ignored when `error` is set.
        tz_name: IANA timezone name used to format the "As of ..." freshness
            line and embedded (as JSON) for the client-side chart JS.
            Defaults to "UTC".
        device_eui: the station's device EUI, embedded (as JSON) for the
            client-side chart JS to build its fetch URLs. Defaults to "".
        forecast_html: pre-rendered forecast section HTML from
            `render_forecast_section`, inserted after the tile grid.
            Defaults to "".
        air_quality_html: pre-rendered Air Quality tile HTML from
            `render_air_quality_tile`, inserted as an extra tile in the grid.
            Defaults to "".
        error: human-readable error message to show instead of the
            dashboard, or None for the success path.
        device_name: the station's SenseCAP display name to append to the
            page title as " - <device_name>", or None to omit the suffix.
        units: dict of category -> currently-selected unit string (see
            `_unit_preferences.current_units()`), shown by the unit picker
            regardless of `error` — it's a global page control, not part of
            the readings display. Defaults to `_unit_preferences.current_units()`
            when omitted (every real caller passes it explicitly; the
            default only matters for callers — e.g. tests — that don't care
            about the picker's exact contents).
        warnings_html: pre-rendered station-warning banner from
            `render_station_warnings`, shown under the "As of" line.
            Defaults to "".
        cards_html: pre-rendered Sun & Moon/Derived/Records/Wind Rose/Radar
            cards from `build_cards_html`, shown between the tile grid and
            the forecast. Defaults to "".
        alerts_html: pre-rendered National Weather Service alerts from
            `_nws_alerts.build_alerts_html`, shown under the station
            warnings, above the tiles. Defaults to "".

    Returns:
        A complete HTML document as a string, ready to hand to
        `common.respond_html`.
    """
    if units is None:
        units = current_units()
    if error:
        body = f'<p class="error">{html.escape(error)}</p>'
    elif not readings:
        body = f"<p>{html.escape(i18n.t('No readings available for this device yet.'))}</p>"
    else:
        parts = []
        latest = latest_time(readings)
        if latest:
            parts.append(f'<p class="updated">{html.escape(i18n.tf("As of {0}", format_time(latest, tz_name)))}</p>')
        parts.append(warnings_html)
        parts.append(alerts_html)
        parts.append('<div class="grid">')
        parts.extend(render_tile(r) for r in readings)
        parts.append(air_quality_html)
        parts.append("</div>")
        parts.append(cards_html)
        parts.append(forecast_html)
        body = "\n".join(parts)

    # device_name is None whenever it couldn't be resolved (no config, no
    # position/name on file, SenseCAP unreachable, etc.) — the title just
    # falls back to the bare "SenseCAP Weather" rather than showing an error,
    # same degrade-gracefully approach as the forecast/Air Quality sections.
    page_title = "SenseCAP Weather" + (f" - {device_name}" if device_name else "")

    return PAGE_TEMPLATE.format(
        lang=i18n.html_lang(),
        t=_template_text(),
        i18n_json=json.dumps({
            "loading": i18n.t("Loading…"),
            "requestFailed": i18n.t("Request failed"),
            "noData": i18n.t("No data available for this range."),
            "loadFailed": i18n.t("Could not load history: {0}"),
        }),
        body=body,
        units_row=render_units_row(units),
        device_eui_json=json.dumps(device_eui),
        tz_name_json=json.dumps(tz_name),
        page_title=html.escape(page_title),
    )


def add_feels_like_display(readings, units):
    """Attach the Temperature reading's formatted feels-like temperature.

    Args:
        readings: list of reading dicts from `fetch_current_readings`;
            modified in place — the "4097" reading gets a
            "feels_like_display" string (e.g. "28.4 °F") when wind chill or
            heat index applies (see `_weather_readings.feels_like_c`).
        units: dict of category -> chosen unit string.

    Returns:
        None.
    """
    values = {r["measurement_id"]: as_float(r.get("value")) for r in readings}
    feels = feels_like_c(values.get("4097"), values.get("4098"), values.get("4105"))
    if feels is None:
        return
    for r in readings:
        if r["measurement_id"] == "4097":
            r["feels_like_display"] = format_reading("4097", feels, r["unit"], units)


def add_daily_summary_display(readings, config, device_eui, units):
    """Attach each reading's formatted 24-hour low/high and 3-hour trend, for `render_tile`.

    Best-effort: if `fetch_daily_summary` fails for any reason the
    readings are left untouched and the tiles simply have no low/high or
    trend line — they're supplementary, not worth failing the page for.

    Args:
        readings: list of reading dicts from `fetch_current_readings`;
            modified in place — each one with a range gets an
            "extremes_display" (low, high) pair, formatted exactly like
            its own "display" value (unit conversion, rain's one decimal),
            and each one with a trend a "trend_display" (direction, text)
            pair.
        config: dict of settings loaded from config.ini.
        device_eui: the SenseCAP device EUI the readings are for.
        units: dict of category -> chosen unit string (see
            `_unit_preferences.current_units()`).

    Returns:
        The `fetch_daily_summary` dict (reused by `build_cards_html`), or
        None if it failed.
    """
    try:
        summary = fetch_daily_summary(config, device_eui)
    except Exception:
        return None
    extremes, trends = summary.get("extremes", {}), summary.get("trends", {})
    for r in readings:
        low_high = extremes.get(r["measurement_id"])
        if low_high:
            r["extremes_display"] = tuple(
                format_reading(r["measurement_id"], value, r["unit"], units) for value in low_high
            )
        trend = trends.get(r["measurement_id"])
        if trend:
            r["trend_display"] = (
                trend_direction(r["measurement_id"], trend),
                format_trend(r["measurement_id"], trend, r["unit"], units),
            )
    return summary


def build_cards_html(readings, summary, config, device_eui, lat, lon, tz_name, units, now_s=None):
    """The Sun & Moon, Derived, Records and Wind Rose cards, then the Radar card.

    Best-effort throughout: each card renders its own "unavailable" note
    when its inputs are missing, and a failed records update just leaves
    the Records card on its placeholder.

    Args:
        readings: the page's reading dicts (for current values).
        summary: `fetch_daily_summary` output, or None.
        config: dict of settings loaded from config.ini.
        device_eui: the station's device EUI.
        lat: station latitude, or None.
        lon: station longitude, or None.
        tz_name: IANA timezone name.
        units: the visitor's display units.
        now_s: Unix seconds; defaults to now.

    Returns:
        HTML: a `.card-grid` of four cards, followed by the radar card (or
        nothing for it, without a position).
    """
    summary = summary or {}
    values = {r["measurement_id"]: as_float(r.get("value")) for r in readings}
    try:
        records = get_records(config, device_eui, tz_name, summary.get("today") or {}, now_s)
    except Exception:
        records = None
    cards = [
        render_sun_moon_card(lat, lon, tz_name, now_s),
        render_derived_card(values, summary.get("extremes") or {}, lat, units, records, now_s, tz_name),
        render_records_card(records, units),
        render_wind_rose_card(summary.get("wind_rose"), units, device_eui),
    ]
    return '<div class="card-grid">' + "".join(cards) + "</div>" + render_radar_section(lat, lon)


def build_warnings_html(readings, config, device_eui, tz_name, now_ms=None):
    """The station-warning banner for the page, best-effort.

    Args:
        readings: the page's reading dicts (for the newest reading time).
        config: dict of settings loaded from config.ini.
        device_eui: the station's device EUI.
        tz_name: IANA timezone for the "since" time.
        now_ms: the current epoch ms; defaults to now.

    Returns:
        `render_station_warnings`' HTML. A failed status fetch just means no
        offline/battery warnings; the staleness check needs only the readings.
    """
    if now_ms is None:
        now_ms = round(time.time() * 1000)
    try:
        status = fetch_station_status(device_eui, config)
    except Exception:
        status = None
    latest = latest_time(readings)
    warnings = station_warnings(parse_iso_to_epoch_ms(latest), status, now_ms)
    return render_station_warnings(warnings, now_ms, format_time(latest, tz_name))


def main():
    """Handle one CGI invocation of this endpoint end to end.

    Loads config, parses the query string, resolves the device EUI, fetches
    the current readings plus (best-effort) the device's position/name,
    renders the forecast, NWS alerts and Air Quality sections, and writes the rendered
    HTML dashboard as the HTTP response — either the successful page, a
    structured error page for a known `common.ApiError`, or a generic 500
    error page for anything unexpected. Takes no arguments and returns
    nothing; all input/output happens through the CGI environment
    (`common.get_query_params`) and stdout (`common.respond_html`).
    """
    # Defaults used if config loading itself fails before it can set real
    # values, so the exception handlers below still have something valid to
    # pass to render_page().
    tz_name = "UTC"
    device_eui = ""
    # Read once up front (a pure cookie read, can't fail) so it's available
    # to every render_page() call below, including the error-path ones —
    # the unit picker is a global page control, shown even when the
    # dashboard itself couldn't load.
    units = current_units()
    try:
        config = common.load_config()
        tz_name = config["timezone"]
        params = common.get_query_params()
        # Required by SenseCAP; falls back to config.ini's `device_eui`
        # when the caller doesn't supply one explicitly.
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])

        readings, error, status = fetch_current_readings(config, device_eui, units)
        warnings_html = ""
        summary = None
        if not error:
            summary = add_daily_summary_display(readings, config, device_eui, units)
            add_feels_like_display(readings, units)
            warnings_html = build_warnings_html(readings, config, device_eui, tz_name)

        lat = lon = None
        position_error = None
        device_name = None
        if not error:
            try:
                lat, lon = get_device_position(device_eui, config)
            except common.ApiError as exc:
                position_error = exc.message
            except Exception as exc:  # pragma: no cover - defensive fallback
                position_error = i18n.tf("Unexpected error: {0}", exc)
            try:
                device_name = get_device_name(device_eui, config)
            except Exception:
                device_name = None  # page title just omits the " - <name>" suffix

        forecast_html = render_forecast_section(lat, lon, tz_name, units, position_error) if not error else ""
        alerts_html = build_alerts_html(lat, lon, tz_name) if not error else ""
        air_quality_html = render_air_quality_tile(lat, lon) if not error else ""
        cards_html = (
            build_cards_html(readings, summary, config, device_eui, lat, lon, tz_name, units) if not error else ""
        )
        common.respond_html(
            status,
            render_page(
                readings, tz_name, device_eui, forecast_html, air_quality_html,
                error=error, device_name=device_name, units=units, warnings_html=warnings_html,
                cards_html=cards_html, alerts_html=alerts_html,
            ),
        )
    except common.ApiError as exc:
        # A known, well-formed failure — render an error page rather than
        # raw JSON, matching this endpoint's HTML-only contract.
        common.respond_html(exc.status, render_page([], tz_name, device_eui, error=exc.message, units=units))
    except Exception as exc:  # pragma: no cover - defensive fallback
        # Anything unforeseen: don't crash the CGI process silently, render
        # a generic 500 error page with the exception text for debugging.
        common.respond_html(500, render_page([], tz_name, device_eui, error=i18n.tf("Unexpected error: {0}", exc), units=units))


if __name__ == "__main__":
    # Entry point when Apache/mod_cgi executes this file directly.
    main()
