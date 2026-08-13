# Apache implementation

Implements the SenseCAP [Device Data API](https://sensecap-docs.seeed.cc/device_data.html)
as CGI endpoints under Apache, proxying requests to the SenseCAP portal and
returning its JSON responses unmodified.

## Layout

- `cgi-bin/` — one Python 3 CGI script per SenseCAP device data endpoint, plus
  `_common.py` (shared config loading, auth, and error handling) and
  `_weather_readings.py` / `_measurements.py` / `_weather_icons.py` (shared
  fetch, labels, unit conversion, and icons behind the two human-readable
  weather pages).
- `config/config.ini.example` — template for your SenseCAP API ID and API key.
- `conf/weatherstation.conf` — Apache config snippet (ScriptAlias + CGI setup).

No third-party packages are required — everything uses the Python 3 standard
library, so no virtualenv or `pip install` is needed on the Pi/macOS host.

## Setup

1. Copy the config template and fill in your credentials (from the SenseCAP
   Portal: *Security → Access API keys → Create Access Key*):
   ```
   cp apache/config/config.ini.example apache/config/config.ini
   ```
2. Point Apache at `apache/conf/weatherstation.conf` (see the comments in
   that file for the macOS/httpd vs Raspberry Pi/apache2 steps) and reload
   Apache.
3. Confirm `mod_cgi` is enabled — Raspberry Pi OS: `sudo a2enmod cgi`; macOS
   httpd: uncomment the `cgi_module` line in `httpd.conf`.

## Endpoints

All endpoints require `device_eui` — either as a query param, or as a
fallback via `device_eui` in `config.ini` (used when the request omits it) —
and return the upstream SenseCAP JSON response (or `{"error": "..."}` with a
non-2xx status if the request is invalid or the upstream call fails).

| Path | SenseCAP API | Notes |
|---|---|---|
| `/api/view_latest_telemetry_data.py` | `view_latest_telemetry_data` | Most recent reading(s) for a device |
| `/api/list_telemetry_data.py` | `list_telemetry_data` | Historical readings; supports `limit`, `time_start`, `time_end` (ms) |
| `/api/aggregate_chart_points.py` | `aggregate_chart_points` | Averaged readings bucketed by `interval` minutes |
| `/api/current_weather_txt.py` | `view_latest_telemetry_data` | **Not raw JSON** — renders the latest readings as a plain HTML table. Temperature shows °C and °F; pressure shows mmHg; wind speed/gust show knots — see `MEASUREMENT_FORMATTERS` in `_weather_readings.py`. |
| `/api/current_weather.py` | `view_latest_telemetry_data` | **Not raw JSON** — same data as `current_weather_txt.py`, rendered as a graphical dashboard: icon-led stat tiles (`_weather_icons.py`), a rotating compass needle for wind direction, and a risk-tier badge (Low/Moderate/High/Very High/Extreme) for UV Index. Supports light/dark mode. Click a tile to open a smoothed history chart for that measurement (24 Hours / 1 Week / 1 Month), backed by `weather_history.py`. |
| `/api/weather_history.py` | `list_telemetry_data` | **Not raw JSON** — used by `current_weather.py`'s chart modal. Takes `measurement_id` (required) and `range` (required: `24h`, `7d`, or `30d`) instead of `time_start`/`time_end`; returns `{"label", "unit", "points": [[epoch_ms, converted_value], ...]}` in the same converted units as the tiles (see `HISTORY_RANGES`/`fetch_history` in `_weather_readings.py`). Not meant to be called directly, but works standalone. |

Both human-readable pages show the "As of" time in the `timezone` configured in `config.ini` (`[display]` section), not UTC, and only take `device_eui` as a param — they always show every measurement.

Optional params on the three raw-JSON endpoints: `channel_index`, `measurement_id`.

Examples:
```
curl "http://localhost/api/view_latest_telemetry_data.py?device_eui=2CF7F1C0XXXXXXXX"
curl "http://localhost/api/current_weather_txt.py"   # plain HTML table, uses config.ini's device_eui
curl "http://localhost/api/current_weather.py"       # graphical dashboard, click a tile for its history chart
curl "http://localhost/api/weather_history.py?measurement_id=4097&range=7d"   # what the chart fetches
```

## Testing without Apache

Each script is a normal CGI program, so it can be run directly by setting
`QUERY_STRING` and reading stdout:
```
QUERY_STRING="device_eui=2CF7F1C0XXXXXXXX" python3 apache/cgi-bin/view_latest_telemetry_data.py
```
