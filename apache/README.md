# Apache implementation

Implements the SenseCAP [Device Data API](https://sensecap-docs.seeed.cc/device_data.html)
as CGI endpoints under Apache, proxying requests to the SenseCAP portal and
returning its JSON responses unmodified.

## Layout

- `cgi-bin/` — one Python 3 CGI script per SenseCAP device data endpoint, plus
  `_common.py` (shared config loading, auth, and error handling),
  `_weather_readings.py` / `_measurements.py` / `_weather_icons.py` (shared
  fetch, labels, unit conversion, and icons behind the two human-readable
  weather pages), `_device_position.py` (the station's location, from
  SenseCAP itself — see "Station location" below), `_forecast.py` (National
  Weather Service forecast), `_nws_alerts.py` (National Weather Service
  watches, warnings and advisories), and `_air_quality.py` (Open-Meteo air
  quality) — see below for all three. `_astronomy.py`, `_derived.py`, `_records.py` and
  `_wind_rose.py` compute the dashboard's extra cards, and
  `_dashboard_cards.py` renders them (see "Sun & Moon, Derived, Records,
  Wind Rose and Radar" below). `_i18n.py` and `_translations.py` translate
  the two weather pages (see "Translations" below).
- `config/config.ini.example` — template for your SenseCAP API ID/API key.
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

On a Raspberry Pi 4 running Ubuntu + Apache2, `apache/scripts/install_pi.sh`
automates all of the above (packages, CGI module, `weatherstation.conf`,
permissions, firewall) — see the comment header in that script for usage. It
deploys a copy of `apache/` to `/opt/weatherstation` by default rather than
serving directly from your clone, so file permissions stay predictable
regardless of where/how you checked the repo out; re-run it after `git pull`
to sync code changes (it leaves `config.ini`, `cache/` and `data/` alone). The first
time it creates `config.ini`, it interactively prompts for your Device EUI,
Application ID, and API Key and writes them straight in (or take them from
`--device-eui`/`--api-id`/`--api-key` for a non-interactive install) — no
manual editing needed unless you leave a field blank.

`apache/scripts/uninstall_pi.sh` reverses it: disables/deletes the Apache
site config and the deployed install directory (confirming first, unless
`-y`), optionally backing up `config.ini` first (`--keep-config PATH`).
Apache itself, mod_cgi/mod_cgid, and any `ufw` rule are left in place by
default since other sites on the host may depend on them — see its comment
header for the flags that also remove those.

## Endpoints

All endpoints require `device_eui` — either as a query param, or as a
fallback via `device_eui` in `config.ini` (used when the request omits it) —
and return the upstream SenseCAP JSON response (or `{"error": "..."}` with a
non-2xx status if the request is invalid or the upstream call fails).

| Path | SenseCAP API | Notes |
|---|---|---|
| `/api/view_latest_telemetry_data.py` | `view_latest_telemetry_data` | Most recent reading(s) for a device. **Cached** — see below |
| `/api/list_telemetry_data.py` | `list_telemetry_data` | Historical readings; supports `limit`, `time_start`, `time_end` (ms) |
| `/api/aggregate_chart_points.py` | `aggregate_chart_points` | Averaged readings bucketed by `interval` minutes |
| `/api/current_weather_txt.py` | `view_latest_telemetry_data` | **Not raw JSON** — renders the latest readings as a plain HTML table. Temperature shows °C and °F; pressure shows mmHg; wind speed/gust show knots — see `MEASUREMENT_FORMATTERS` in `_weather_readings.py`. |
| `/api/current_weather.py` | `view_latest_telemetry_data` | **Not raw JSON** — same data as `current_weather_txt.py`, rendered as a graphical dashboard: icon-led stat tiles (`_weather_icons.py`), a rotating compass needle for wind direction, and a risk-tier badge (Low/Moderate/High/Very High/Extreme) for UV Index. Supports light/dark mode. Click a tile — including Air Quality — to open a smoothed history chart for that measurement (24 Hours / 1 Week / 1 Month). Below the tiles: a 24-hour and 7-day forecast from the National Weather Service — see below. |
| `/api/weather_history.py` | `list_telemetry_data` | **Not raw JSON** — used by `current_weather.py`'s chart modal for the SenseCAP tiles. Takes `measurement_id` (required) and `range` (required: `24h`, `7d`, or `30d`) instead of `time_start`/`time_end`; returns `{"label", "unit", "points": [[epoch_ms, converted_value], ...]}` in the same converted units as the tiles (see `HISTORY_RANGES`/`fetch_history` in `_weather_readings.py`). Not meant to be called directly, but works standalone. |
| `/api/wind_rose.py` | `list_telemetry_data` (twice: Wind Direction and Wind Speed) | **Not JSON** — returns an HTML fragment, the Wind Rose card's body (SVG and summary line) for `range` (required: `24h`, `7d` or `30d`), which `current_weather.py`'s range buttons swap in. Takes `device_eui` with the usual config.ini fallback, and labels speeds in the visitor's unit cookie. Uncached. See `fetch_wind_rose` in `_wind_rose.py`. |
| `/api/air_quality_history.py` | *(none — Open-Meteo, via the station's SenseCAP position)* | **Not raw JSON** — used by the chart modal for the Air Quality tile specifically. Takes `device_eui` (to look up the station's position — same fallback-to-config.ini rule as the other endpoints) and `range` (`24h`/`7d`/`30d`); returns the same `{"label", "unit", "points": [...]}` shape as `weather_history.py` so the frontend chart code doesn't need to know which source it's plotting. See "Air Quality" below. |

Both human-readable pages show the "As of" time in the `timezone` configured in `config.ini` (`[display]` section), not UTC, and only take `device_eui` as a param — they always show every measurement.

Optional params on the three raw-JSON endpoints: `channel_index`, `measurement_id`.

Examples:
```
curl "http://localhost/api/view_latest_telemetry_data.py?device_eui=2CF7F1C0XXXXXXXX"
curl "http://localhost/api/current_weather_txt.py"   # plain HTML table, uses config.ini's device_eui
curl "http://localhost/api/current_weather.py"       # graphical dashboard, click a tile for its history chart
curl "http://localhost/api/weather_history.py?measurement_id=4097&range=7d"   # what the chart fetches
```

## Caching

SenseCAP only refreshes `view_latest_telemetry_data` (the data behind
`view_latest_telemetry_data.py`, `current_weather.py`, and
`current_weather_txt.py`) roughly every 5 minutes — a live re-fetch sooner
than that just returns the same reading. Those three endpoints cache the
response under `apache/cache/` (gitignored, created automatically) and reuse
it as long as it's still under 5 minutes old, measured from **the reading's
own timestamp**, not from when it was fetched. `list_telemetry_data.py`,
`aggregate_chart_points.py`, `weather_history.py` and `wind_rose.py` are not cached — a
time-ranged query has no single timestamp to judge staleness by. See
`_cache.py` and `common.fetch_sensecap_cached()` in `_common.py`.

The Air Quality tile's *current* reading is cached the same way: Open-Meteo
buckets its "current" AQI to the hour (its own reported `time` only advances
once an hour), so `_air_quality.get_air_quality()` reuses `_cache.py` and
caches it for up to 60 minutes, keyed off that same reported hour rather
than fetch time — the same principle as SenseCAP's cache, just a different
duration to match Open-Meteo's coarser update cadence. The Air Quality
forecast and history calls are **not** cached, for the identical reason
`list_telemetry_data`/`aggregate_chart_points` aren't: both return
multi-point time series with no single "the data" timestamp to judge
staleness by (and the NWS weather forecast this sits next to on the page
was never cached either, for the same reason).

The Rain Accumulation tile's computed rolling-24h total (see below) is
also cached, for up to 5 minutes — same duration as SenseCAP's own cache,
since it's derived from SenseCAP data that only changes that often
anyway, so a shorter cache would just mean paying for an identical extra
`list_telemetry_data` fetch (up to 600 points) for no new information.
Unlike the caches above, this one is keyed off fetch time rather than a
reading's own timestamp — what's cached is already a total for a 24-hour
window ending near "now," not a single reading with its own meaningful
observation time (see `_rain_last_24h_mm()` in `_weather_readings.py`).

The station's position (see below) is cached too, for up to 24 hours — it's
static, manually-entered metadata with no natural "reading timestamp" the
way telemetry has, so `_device_position.py` keys its cache entry off fetch
time instead (the sensible fallback for genuinely static data, versus
SenseCAP/Open-Meteo's time-series data which key off the data's own
timestamp).

## Station location

Both the forecast and the Air Quality tile need a location — SenseCAP has
neither a forecast API nor air-quality sensor data, so both pull from
external, location-based services instead (see below). That location comes
from the station's own registered position on SenseCAP itself (Device
Management API's `view_devices`, via `_device_position.py`), **not** a
`config.ini` setting — this used to be a separate `[location]` section
there, which in practice could (and did) drift out of sync with whatever
was actually set in the SenseCAP Portal. Now there's one source of truth.

If the forecast or Air Quality tile say no position is available, set one
for the device in the SenseCAP Portal (`position_source: 0` in the API
response means it's manually entered there — SenseCAP hardware without its
own GPS has no other way to report a position).

## Unit preferences

`current_weather.py` shows a small Temperature/Pressure/Wind Speed picker
under the page title (Celsius/Fahrenheit; inHg/mmHg/hPa;
m/s/knots/mph/km-h/smoots-per-fortnight — yes, really; see
`_weather_readings.py`'s `mps_to_smoots_per_fortnight()`). This app has no
accounts/sessions, so the choice is
stored as a plain browser cookie (`unit_temperature`/`unit_pressure`/
`unit_speed`, 1-year expiry) rather than server-side — picking a new option
just sets that cookie and reloads the page. `_unit_preferences.py` reads
those cookies back (via `HTTP_COOKIE`) on every request, validates each
against its category's option set, and falls back to that category's
default (Fahrenheit/inHg/knots — matching the fresh-install default on
iOS/macOS/watchOS) for anything missing or unrecognized. `_weather_readings.py`'s
`format_reading()`/`convert_value()` take the resulting dict and do the
actual conversion, mirroring `UnitPreferences.swift`'s
`TemperatureUnit`/`PressureUnit`/`SpeedUnit` enums (same option sets, same
conversion math) on the three native apps.

`current_weather_txt.py` and `weather_history.py` have no picker UI of
their own but read the same cookies, so a choice made on `current_weather.py`
carries over to both automatically — including the history chart's y-axis,
which needs no client-side conversion logic at all as a result: it just
plots whatever `unit` the JSON response reports.

## Forecast (current_weather.py only)

The 24-hour and 7-day forecast at the bottom of `current_weather.py` comes
from the [National Weather Service API](https://api.weather.gov) (free, no
API key, **US locations only**), using the station's SenseCAP position (see
above). No position on file, or NWS unreachable, and the forecast section
just shows "Forecast unavailable: ..." instead of breaking the rest of the
page. `_forecast.py` maps each period's `shortForecast` text (e.g. "Mostly
Sunny", "Chance Rain Showers") to an icon by keyword; see `_ICON_KEYWORDS`
there to extend it.

Temperature and wind also honor the "Unit preferences" cookies above — NWS
itself only ever reports Fahrenheit/mph, so `_forecast.py` normalizes each
value to this app's canonical Celsius/m/s (`fahrenheit_to_celsius`/
`mph_to_mps` in `_weather_readings.py`) before running it through the same
`TEMPERATURE_CONVERTERS`/`SPEED_CONVERTERS` the SenseCAP tiles use. Wind is
the trickier of the two: NWS reports it as free text, not a clean number
("10 mph", or a range like "5 to 10 mph"), so `_convert_wind_text()`
regex-parses out each number, converts it, and rebuilds the same shape with
the new numbers/unit suffix — skipped entirely (returning NWS's text
verbatim) when mph is what's already selected, to avoid a pointless lossy
round-trip. `get_hourly_forecast()`/`get_daily_forecast()` both take the
`units` dict and do this conversion once, at fetch time, same as
`fetch_current_readings()`/`fetch_history()` do for SenseCAP's own
readings — `render_hour_card()`/`render_day_card()` just display whatever
they're handed.

Each hour/day card also shows an AQI figure (colored by risk tier, same
palette as the Air Quality tile's badge — see below), from
`_air_quality.get_air_quality_forecast()`. Open-Meteo's AQI forecast horizon
(~4-5 days) is shorter than NWS's 7-day one, so the last day or two of the
7-Day Forecast just won't have an AQI badge — that's expected, not a bug.
This AQI-forecast fetch has its own independent failure mode from the NWS
one: if Open-Meteo is down but NWS isn't, the weather forecast still
renders normally, just without any AQI figures.

## NWS alerts (current_weather.py / current_weather_txt.py)

Both pages show every National Weather Service alert in force for the
station's SenseCAP position (watches, warnings, advisories and statements)
above the readings, one expandable banner each, from
`https://api.weather.gov/alerts/active?point=<lat>,<lon>&status=actual`.
The banner's colour follows NWS's severity: purple for Extreme, red for
Severe, orange for Moderate, yellow for Minor, grey for Unknown. Its title
is the event and when it ends; expanding it (a native `<details>`, no
JavaScript) shows the headline, start and end times, affected area,
description, what to do, and the issuing office.

`_nws_alerts.py` applies the rules every platform shares: cancellations and
alerts that have already ended are dropped, alerts with the same event and
headline are shown once (NWS repeats an alert for overlapping zones), the
rest are sorted most severe first and then by start time, and NWS's
hard-wrapped text is re-flowed into paragraphs.

No position on file, or a position outside NWS coverage (NWS answers HTTP
400), shows no alerts section at all. Any other failure (NWS unreachable or
erroring) shows a one-line "Couldn't check National Weather Service alerts"
note instead, so a missing banner is never mistaken for "no alerts".
Alerts aren't cached: they're fetched on every page load, like the forecast.

## Air Quality (current_weather.py only)

SenseCAP also has no air-quality sensor data for this device (no CO2/PM2.5
probe attached). The Air Quality tile instead comes from the
[Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api)
(free, no API key, global coverage), using the station's SenseCAP position
(see "Station location" above). It shows the U.S. AQI value and a risk
badge (Good / Moderate / Unhealthy for Sensitive Groups / Unhealthy / Very
Unhealthy / Hazardous — see `_AQI_TIERS` in `_air_quality.py`) plus the
current PM2.5 reading. Like the SenseCAP tiles, it's clickable and opens the
same 24h/7d/30d smoothed history chart — but backed by
`air_quality_history.py` (Open-Meteo's hourly history, not
`weather_history.py`/SenseCAP). The tile's `data-chart-source="air-quality"`
attribute is what tells the shared frontend JS which endpoint to call; see
`openChart()`/`loadChart()` in `current_weather.py`. Open-Meteo actually has
real 30-day AQI history available (unlike a newly-provisioned SenseCAP
device), so the "1 Month" range on this tile is usually far richer than on
the others. Same graceful-degradation behavior as the forecast: no position
on file, or an unreachable API, just means no tile at all, not a broken page.

## Rain Accumulation (current_weather.py / current_weather_txt.py)

SenseCAP's Rain Accumulation measurement (`4213`) is a running total
*since the station was last reset* — it can run for weeks or months
between physical resets, so relaying it straight through (as this used to
do) would make the figure grow more and more disconnected from "how much
has it actually rained" the longer the station goes without a reset. Both
human-readable pages show a computed **rolling 24-hour total** instead —
`fetch_current_readings()` (`_weather_readings.py`) fetches `4213`'s
history for the trailing 24 hours (the same `list_telemetry_data` call
`weather_history.py`'s "24 Hours" chart range uses) and sums only the
(non-negative) increase between each consecutive pair of readings via
`rolling_rain_total_mm()`. If the raw counter is ever found to be *lower*
than the reading before it, that means the station's own counter was
reset independently sometime in between — the whole post-reset reading is
counted as new rain rather than lost, so the total can never go negative.
The tile's label is "Rain (Last 24h)", not "Rain Accumulation", so it
reads correctly on its own without needing this explanation (see
`_measurements.py`'s `MEASUREMENT_LABELS`). Both rain tiles — this one and
Rainfall (hourly) — always render with exactly one decimal place
(`RAIN_ONE_DECIMAL_MEASUREMENT_IDS`) rather than `format_value()`'s
general `%g` treatment: a rain figure is a sum of 0.254 mm tipping-bucket
increments, so `%g` shows a tail of digits ("3.048") that reads as
precision the measurement doesn't have, and sheds decimals as the figure
crosses each order of magnitude. If the extra history fetch
this needs fails, the tile is simply omitted that cycle rather than
falling back to SenseCAP's misleading raw value — same graceful
degradation as the Air Quality tile above. `view_latest_telemetry_data.py`
and `list_telemetry_data.py` are unaffected by any of this — they remain
byte-for-byte SenseCAP passthroughs, exactly like every other raw-JSON
endpoint; this computed figure only ever appears on the two human-readable
pages.

### The Rain Accumulation chart

The same "a since-reset counter isn't a rainfall figure" problem applies to
the history chart behind that tile, and is fixed the same way. Every other
measurement charts the values SenseCAP reports; `4213` would chart as a line
that only ever climbs, at a magnitude and baseline unrelated to the tile it
was opened from. So `weather_history.py` returns, for each point, **the rain
that fell in the 24 hours ending at that point** — `rain_trailing_totals()`
in `_weather_readings.py`. Every point then answers the same question the
tile does, just asked at that point's own moment rather than at "now", and
the newest point equals the tile's own figure exactly.

Two details worth knowing:

- **The fetch reaches back further than the chart draws.** The leftmost
  plotted point needs a full 24 hours of readings behind it too, so
  `weather_history.py` passes `fetch_history()` a `lead_in_ms` of
  `RAIN_TRAILING_WINDOW_MS` (24h) — a "1 Month" chart fetches 31 days — and
  `rain_trailing_totals()` drops those lead-in points from what it returns.
  The `limit` cap is scaled by the same proportion so the lead-in can't crowd
  out the range's own points.
- **Each window's total is computed against a reset-safe cumulative**, not by
  subtracting two raw readings (a raw subtraction across a station reset
  would report *negative* rainfall), and it baselines on the first reading
  *inside* each window — the same convention `rolling_rain_total_mm()` uses,
  which is what keeps the chart's newest point equal to the tile. Where the
  history doesn't reach a full window back (a station newer than 24 hours,
  say), the total is computed from whatever is there, under-reporting rather
  than failing.

`rain_trailing_totals()` is deliberately kept out of `fetch_history()` itself
so that `_rain_last_24h_mm()` still sees the raw since-reset series it
computes the tile's total from; only the chart endpoint applies it.

**Total for the period shown.** Under Min/Max, this chart also shows the
rain that fell across exactly what's on screen: the whole selected range, or
the zoomed-in window, recomputed on every zoom and scroll. The plotted
points can't give that figure, because their 24-hour windows overlap. So
`rain_trailing_totals()` also returns a `cumulative` array alongside
`points`, holding the reset-safe running total at each returned point, and
the page's `showRainTotal()` subtracts the entry at the first visible point
from the entry at the last one. That's the same result
`rolling_rain_total_mm()` gives over those raw readings, so it follows the
tile's rules: resets are handled the same way, and the first reading in view
is the baseline.

## Trends, feels-like, and station warnings (current_weather.py / current_weather_txt.py)

The Temperature and Barometric Pressure tiles show the change over the
last 3 hours under their low/high line, e.g. "↗ +1.2 hPa in 3h".
`_weather_readings.py`'s `trend_from_points()` compares the newest reading
with the one closest to 3 hours earlier, which must be within 45 minutes of
that mark. A change under 0.5 °C or 70 Pa counts as steady (→), and
`format_trend()` converts both ends to the display units before
subtracting. The trend comes out of the same all-measurements 24-hour
`list_telemetry_data` request as the low/high line: `fetch_daily_summary()`
returns both, cached together as `daily_summary`, and `fetch_daily_extremes()`
is now a thin wrapper over it.

The Temperature tile also gets a "Feels like" line. `feels_like_c()`
computes NWS wind chill (≤ 50 °F, wind ≥ 3 mph) or heat index (≥ 80 °F),
shown only when it's at least 1 °F from the actual temperature.

Both pages put a warning above the tiles when the station has a problem.
`_station_status.py`'s `station_warnings()` raises one when the newest
reading is older than 30 minutes (or 3 report intervals, if the station
reports less often), when SenseCAP reports the station offline (only if the
readings aren't already stale), or when it flags the battery low. Online,
battery and report interval come from SenseCAP's
`view_device_running_status` (`fetch_station_status()`, cached for 5
minutes). If that call fails, the pages still render, and the staleness
check still works from the readings alone. Same rules as the native apps'
`StationHealth` (see [`ios/README.md`](../ios/README.md)'s "Station
warnings").

## Sun & Moon, Derived, Records, Wind Rose and Radar (current_weather.py only)

Below the tiles, the dashboard shows four cards and a radar map. All of them
use the station's SenseCAP position and the readings the page already
fetches. The only new network requests are the Records backfill and the
radar's frames.

- **Sun & Moon** (`_astronomy.py`): sunrise, sunset, day length, moonrise,
  moonset and phase (name, % lit, dates of the next full and new moon). It's
  computed locally with the Astronomical Almanac's low-precision solar and
  lunar series. Rise and set are found by sampling altitude every 10 minutes
  across the local day and bisecting each horizon crossing. That covers days
  with no moonrise or moonset, and polar day and night. Times are within a
  minute or two of the USNO's.
- **Derived** (`_derived.py`): NWS heat index and wind chill, each shown
  separately whenever it's defined (≥ 80 °F; ≤ 50 °F with wind ≥ 3 mph), or
  "—" otherwise. There are also heating/cooling degree days and FAO-56
  Hargreaves reference evapotranspiration (ET₀). Hargreaves needs only the
  temperature range and the latitude, unlike Penman–Monteith, which also
  needs solar radiation. Degree days use a 65 °F (18.3 °C) base. The
  last-24-hour values come from the tiles' low/high, and the month-to-date
  totals come from the Records store.
- **Records** (`_records.py`): the highest and lowest temperature, top gust
  and wettest day, each with its date. SenseCAP keeps only ~3 months of
  readings, so the page builds its own history in
  `apache/data/records-<device_eui>.json` (gitignored, never swept): one
  summary per complete local day. Each page view fetches at most 2 missing
  days, newest first, one all-measurements `list_telemetry_data` request
  each, so a new install fills in its 90 days over ~45 views. A stored day is
  never fetched again, so records keep accumulating past SenseCAP's window.
  Today's running figures come from the 24-hour fetch the tiles already make,
  so today can set a record before it's over. Daily rain is the sum of the
  non-negative steps in Rain Accumulation, so a station reset can't count as
  negative rain. Set `SENSECAP_APACHE_DATA_DIR` to move the directory. The
  Apache user needs write access to it; `install_pi.sh` creates it owned by
  `www-data`.
- **Wind Rose** (`_wind_rose.py`): paired Wind Direction and Wind Speed
  readings over 24 hours, 7 days or 30 days, picked with buttons on the card.
  They're binned into 16 sectors and five speed bands (0.5–2, 2–4, 4–6, 6–8,
  ≥ 8 m/s, labeled in the visitor's speed unit). Readings under 0.5 m/s count
  as calm. The rose is drawn as server-side SVG. The page renders the 24-hour
  rose from its own 24-hour fetch; picking 7 or 30 days fetches the card's
  body from `wind_rose.py` and swaps it in. The browser remembers the pick
  (localStorage) and re-applies it on the next visit. The 30-day request
  asks SenseCAP for up to 12,000 readings per measurement, not the charts'
  6,000, because a month of 5-minute readings is about 8,700.
- **Radar**: an animated map of RainViewer's past ~2 hours of radar frames,
  over OpenStreetMap, centred on the station. It uses
  [Leaflet](https://leafletjs.com/) 1.9.4 from unpkg (pinned with SRI
  hashes) and RainViewer's free
  [public API](https://www.rainviewer.com/api.html) (colour scheme 2,
  smoothed, snow shown). RainViewer's free tiles stop at zoom 7, so Leaflet
  upscales them past that. The free API is for personal use and needs the
  "Weather data by RainViewer" attribution, which the map shows. The card is
  left out when SenseCAP has no position for the station. Every frame gets
  its own tile layer as soon as the frame list arrives, all loading at once
  but hidden. A layer counts as ready on Leaflet's `load` event (all visible
  tiles in) and stops counting on `loading` (a pan or zoom fetching new
  tiles), and the player only steps onto ready frames. The first version
  created each layer only when the animation reached it, so the first cycle
  showed frames whose tiles were still arriving. Because the page doesn't
  reload itself and RainViewer drops frames older than about 2 hours, the
  frame list is reloaded every 10 minutes, keeping the layers of frames that
  are still listed.

## Translations

`current_weather.py` and `current_weather_txt.py` (and the HTML
fragments they load, such as `wind_rose.py`) are shown in French, German,
Spanish, Italian, Dutch, Brazilian or European Portuguese, or English,
following the visitor's browser language — the `Accept-Language` header,
which Apache passes to a CGI script as `HTTP_ACCEPT_LANGUAGE`. That's the
web counterpart of the native apps following the device language; there's
no language picker. `_i18n.negotiate()` takes the supported language with
the highest q-value (header order breaking ties). A region doesn't matter
(`fr-CA` gets French) except for Portuguese, where `pt-BR` gets Brazilian
and any other `pt` tag European Portuguese. An English tag ahead of a
supported language keeps the page in English.

- Strings are keyed by their English text: `i18n.t("Sunrise")`, and
  `i18n.tf("Feels like {0}", value)` where a value goes in (a translation
  may reorder its `{0}`/`{1}` placeholders). A string with no entry just
  shows in English.
- `_translations.py` holds the table: English text → `{language:
  translation}`. Add a key there, in all seven languages, whenever a new
  translatable string is added; `tests/test__i18n.py` checks that every
  entry has every language and keeps every placeholder.
- Dates (`full_date()`, `month_day()`, `weekday_abbr()`) are built from
  `_i18n.py`'s own month/weekday tables, because `strftime`'s `%a`/`%b`
  only produce the C locale's English names. Times switch to 24-hour
  clock outside English.
- Text the page's JavaScript shows (the history chart's status lines,
  the Radar card's Play/Pause, the Wind Rose's failure line) is
  translated server-side and injected as JSON (`I18N` in
  `current_weather.py`'s template, `CFG` in the cards).
- `respond_html()` sends `Content-Language` and `Vary: Accept-Language`,
  so a cache never serves one visitor's language to another. The on-disk
  `_cache.py` entries hold only SenseCAP/Open-Meteo data, never rendered
  text, so they're shared across languages safely.
- Not translated: National Weather Service forecast and alert text (the
  NWS publishes it in English only), numbers (they keep a decimal point in
  every language), and the JSON endpoints. `view_latest_telemetry_data.py`
  and `list_telemetry_data.py` stay byte-for-byte SenseCAP passthroughs,
  and the error messages `_common.py` returns as JSON stay English.

## Testing without Apache

Each script is a normal CGI program, so it can be run directly by setting
`QUERY_STRING` and reading stdout:
```
QUERY_STRING="device_eui=2CF7F1C0XXXXXXXX" python3 apache/cgi-bin/view_latest_telemetry_data.py
```

## Unit tests

`apache/tests/` holds a stdlib-`unittest` suite (no third-party test
packages) covering every `_*.py` helper module and every endpoint script —
network calls are stubbed via `unittest.mock.patch("urllib.request.urlopen")`,
`apache/cache/` is never touched (a `tempfile.TemporaryDirectory()` stands in
for it), `apache/data/` neither (`testutil.py` points
`SENSECAP_APACHE_DATA_DIR` at a temporary directory), and each endpoint script is driven end-to-end through a fake
`QUERY_STRING` with `sys.stdout` captured, asserting on the emitted
status/header lines and JSON/HTML body. Run the whole suite with:
```
python3 -m unittest discover -s apache/tests -v
```
