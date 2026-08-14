# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

The Apache implementation and the iOS app (see below) have code so far. The standalone macOS/Pi app is not yet started.

## Commands (Apache implementation)

All commands assume the repo root as cwd. No third-party packages are required — the CGI scripts use only the Python 3 standard library.

- Set up credentials (once): `cp apache/config/config.ini.example apache/config/config.ini` and fill in your SenseCAP API ID/key. This file is gitignored — never commit it.
- Syntax-check the CGI scripts: `python3 -m py_compile apache/cgi-bin/*.py`
- Run a single endpoint directly (no Apache needed) by setting `QUERY_STRING` and executing it as a script — CGI scripts read params from that env var and write an HTTP-style response (status/header lines, then JSON) to stdout:
  ```
  QUERY_STRING="device_eui=2CF7F1C0XXXXXXXX" python3 apache/cgi-bin/view_latest_telemetry_data.py
  ```
- Full local Apache setup/reload steps (macOS httpd vs Raspberry Pi apache2) are in [apache/README.md](apache/README.md).

## Commands (iOS implementation)

No third-party dependencies (Apple frameworks only, no CocoaPods/SPM packages).

- Regenerate the Xcode project after editing `ios/project.yml` (requires `brew install xcodegen` once): `cd ios && xcodegen generate`
- Compile-check from the command line without a simulator/device destination (useful in environments with no simulator runtime installed): `xcodebuild -project ios/WeatherStation.xcodeproj -target WeatherStation -sdk iphoneos26.5 CODE_SIGNING_ALLOWED=NO build`
- Full setup/architecture notes are in [ios/README.md](ios/README.md).

## Project purpose

A multi-platform application that pulls weather data from the SenseCap Portal (https://sensecap.seeed.cc/portal/) and displays it, using the SenseCAP HTTP APIs documented at https://sensecap-docs.seeed.cc/introduction.html (device data API: https://sensecap-docs.seeed.cc/device_data.html).

## Planned architecture

Three platform targets are planned, to be implemented in this order:

1. **Apache Web Server** (macOS and Raspberry Pi) — in progress, in `apache/`. See below.
2. **Standalone application** for macOS and Raspberry Pi — later.
3. **Swift app** for iOS (iPhone and iPad) — in progress, in `ios/`. See below.

Note: implementation order in this list doesn't imply the iOS app depends on
or reuses the Apache implementation — the two are independent platform
targets that both talk to SenseCAP directly (and, on iOS, will eventually
both need their own forecast integration — see current_weather.py's NWS
section below, not yet ported to iOS).

### Apache implementation (`apache/`)

Each SenseCAP [Device Data API](https://sensecap-docs.seeed.cc/device_data.html) endpoint is a standalone Python 3 CGI script under `apache/cgi-bin/`, run directly by Apache via `mod_cgi` (`apache/conf/weatherstation.conf`) — there is no long-running app process. The three passthrough scripts (`view_latest_telemetry_data.py`, `list_telemetry_data.py`, `aggregate_chart_points.py`) share `apache/cgi-bin/_common.py`, which:

- loads the SenseCAP host/API ID/API key/default `device_eui` from `apache/config/config.ini` (gitignored; template at `apache/config/config.ini.example`) via `load_config()`,
- builds the outbound request with HTTP Basic auth and forwards only the recognized query params — `device_eui` falls back to config's default when the request omits it (`require_param_or_default`); missing it entirely is a 400,
- and passes the upstream JSON response body straight through to the client (`respond`), translating network/config failures into a `{"error": ...}` JSON body with an appropriate status (`respond_json`).

`common.run(build_request, fetch=...)` is the shared entrypoint: each passthrough script just maps incoming query params to the upstream endpoint name/params and hands that to `run`, which loads config, calls SenseCAP via `fetch` (defaults to the plain `fetch_sensecap`), and responds — the auth/error/response plumbing lives in one place.

**Caching**: SenseCAP only refreshes `view_latest_telemetry_data` on its own ~5-minute cadence, so a live re-fetch sooner than that would just return the same reading. `common.fetch_sensecap_cached()` wraps `fetch_sensecap` for that one endpoint specifically: it checks `apache/cache/` (`_cache.py`, gitignored — one JSON file per distinct endpoint+params, keyed by SHA-256) for an entry still under 5 minutes old, where "age" is measured from *the reading's own timestamp* (via `_latest_reading_time_ms`), not from when it was fetched — so one write stays valid across many reads. `view_latest_telemetry_data.py` passes `fetch=common.fetch_sensecap_cached` to `run()`; `_weather_readings.py` (see below) calls it directly. Both share the same cache entry since they request identical params. `list_telemetry_data`/`aggregate_chart_points` (and `weather_history.py`, which wraps the former) are intentionally left uncached — a time-ranged historical query has no single "the data" timestamp to judge staleness by the same way.

`current_weather_txt.py` and `current_weather.py` are the two endpoints that aren't passthroughs — both render the same latest-telemetry data as human-readable HTML (`common.respond_html`) instead of relaying JSON, one as a plain table, the other as an icon-led graphical dashboard. They share `apache/cgi-bin/_weather_readings.py`, which calls `common.fetch_sensecap_cached` directly (not `common.run`, since it needs to parse the JSON rather than relay it), maps each `measurement_id` to a label/unit via `_measurements.py`, and applies human-facing unit conversions (`MEASUREMENT_FORMATTERS`: temperature → °C+°F, pressure Pa → mmHg, wind speed m/s → knots) that the raw passthrough endpoints intentionally don't apply. `current_weather.py` additionally uses `_measurements.py`'s `ICON_KEYS`/`degrees_to_compass`/`uv_risk_tier` and `_weather_icons.py`'s inline SVGs to build the tiles. Add new measurement IDs to `_measurements.py` as new sensor types show up; add new unit conversions to `MEASUREMENT_FORMATTERS` in `_weather_readings.py`.

Each tile on `current_weather.py` is clickable and opens a modal with a history chart for that measurement (24h / 7d / 30d), rendered by vanilla inline JS (hand-rolled SVG line chart with Catmull-Rom smoothing, crosshair+tooltip, no charting library/CDN — the CGI host may be offline) at the bottom of `current_weather.py`'s template. Which endpoint the chart fetches from depends on the clicked tile's `data-chart-source` attribute (JS var `currentChartSource`, set in `openChart()`): SenseCAP tiles (the default, `data-chart-source` absent) hit `/api/weather_history.py`, a non-passthrough endpoint that calls `list_telemetry_data` and reshapes/unit-converts the result into compact `{label, unit, points: [[epoch_ms, value], ...]}` JSON via `_weather_readings.fetch_history()`, reusing the same `MEASUREMENT_VALUE_CONVERTERS` conversion math as the tiles; `HISTORY_RANGES` in `_weather_readings.py` maps each preset range to a time span and a SenseCAP `limit` cap. The Air Quality tile (`data-chart-source="air-quality"`) hits `/api/air_quality_history.py` instead (see below) — same response shape, so `loadChart()`'s rendering code doesn't need to know which source it's plotting.

**Station location**: the forecast and the Air Quality tile both need a location (SenseCAP itself has no forecast API or air-quality sensor data), which comes from `apache/cgi-bin/_device_position.py` — the station's own registered position on SenseCAP (Device Management API's `view_devices`, POST + JSON body, distinct from the GET/query-string Device Data API endpoints `_common.py` wraps), not a `config.ini` setting. This used to be a separate `config.ini` `[location]` section, which could (and did) drift out of sync with what was actually set in the SenseCAP Portal; now there's one source of truth. `get_device_position(device_eui, config)` caches its result for 24 hours via `_cache.py` (device position is static, manually-entered metadata with no natural "reading timestamp," so — unlike the telemetry/AQI caches below — this keys freshness off fetch time, the sensible fallback for genuinely static data) and raises `ApiError` if SenseCAP has no position on file. `main()` resolves it once per request and passes `lat, lon` into both `render_forecast_section()` and `render_air_quality_tile()`, which both degrade gracefully (an inline message for the forecast section; no tile at all for Air Quality) if it's `None`.

`current_weather.py` also renders a 24-hour/7-day forecast below the tiles, sourced from the National Weather Service (`api.weather.gov`) via `apache/cgi-bin/_forecast.py`. `_forecast.py` maps each NWS period's `shortForecast` text to an icon key by keyword (`_ICON_KEYWORDS`) and reuses the icon set in `_weather_icons.py`.

Each hour/day forecast card also shows an AQI figure, from `_air_quality.get_air_quality_forecast()` — colored via the same severity tokens (`--good`/`--warning`/etc.) as the Air Quality tile's badge. This is fetched independently of the NWS call inside `render_forecast_section()` (its own `try`/`except`, defaulting to empty `{"hourly": {}, "daily": {}}` on failure) specifically so an Open-Meteo outage degrades to "no AQI figures" rather than taking down the whole weather forecast. Matching NWS periods (their own ISO timestamps, on the hour) to Open-Meteo's AQI data (also hourly, but a different grid) is done via `nearest_hourly_aqi()`'s tolerance-based lookup for the hourly cards, and by local calendar date (both sides converted through the same `tz_name`) for the daily cards. Open-Meteo's AQI forecast horizon (~4-5 days) is shorter than NWS's 7-day one, so the last day or two of the 7-Day Forecast legitimately has no AQI badge — `render_day_card()`/`render_hour_card()` just omit it when the lookup misses, rather than showing a placeholder.

`current_weather.py`'s tile grid also includes an Air Quality tile, sourced from Open-Meteo's free air-quality API via `apache/cgi-bin/_air_quality.py`. It's clickable like the SenseCAP tiles (see above), backed by `get_air_quality_history()` in `_air_quality.py`, which requests Open-Meteo's hourly history (`past_days`, padded a day beyond each range and trimmed to the exact `[now - span, now]` window server-side) — Open-Meteo actually has real 30-day history available, unlike a newly-provisioned SenseCAP device, so its "1 Month" chart is often far richer than the SenseCAP ones.

**Caching (Air Quality tile)**: `get_air_quality()` — the *current* AQI value behind the tile — is cached the same way as SenseCAP's `view_latest_telemetry_data`: `_air_quality.py` imports `_cache.py` directly (it's deliberately dependency-free, designed for exactly this kind of reuse) and caches for 60 minutes, keyed off *Open-Meteo's own reported hour-bucket timestamp* (`_current_freshness_ms()`, mirroring `_common._latest_reading_time_ms()`) rather than fetch time — 60 minutes instead of SenseCAP's 5 because Open-Meteo's "current" value only changes once an hour, not every 5 minutes. `_fetch_raw()`/`_fetch()` split mirrors `fetch_sensecap`'s raw-bytes-vs-parsed-dict split for the same reason: the cache stores the raw response bytes, and parsing happens identically whether that response came from cache or a live call. `get_air_quality_forecast()` and `get_air_quality_history()` are deliberately left uncached, for the same reason `list_telemetry_data`/`aggregate_chart_points` are: both return multi-point time series with no single "the data" timestamp to key a cache entry's freshness off of.

### iOS implementation (`ios/`)

A SwiftUI app (iOS 26.0+, iPhone + iPad), generated via [XcodeGen](https://github.com/yonaskolb/XcodeGen) from `ios/project.yml` (the source of truth — `WeatherStation.xcodeproj` is also checked in for convenience, regenerate with `xcodegen generate` after editing the yml). Unlike the Apache implementation, it has no server in between — `Networking/SenseCAPClient.swift` (an `actor`) calls SenseCAP's `view_latest_telemetry_data` and `list_telemetry_data` directly over HTTPS with Basic auth, mirroring `apache/cgi-bin/_common.py`'s `fetch_sensecap`. It intentionally duplicates (rather than shares/calls into) the Python backend's logic — labels/units/icons (`Models/Measurement.swift`, mirrors `_measurements.py`), unit conversions (`Formatting/UnitConversion.swift`, same constants as `_weather_readings.py`), and the `list_telemetry_data` response's heterogeneous tuple-of-arrays shape (walked with `JSONSerialization` in `SenseCAPClient.swift`, same approach as the Python side, since it doesn't fit Codable cleanly).

On first launch `OnboardingView` prompts for device EUI/Application ID/API Key, verifies them with a live SenseCAP call, then `CredentialsStore` persists them (EUI in `UserDefaults`, API ID/key in Keychain via `Models/KeychainStore.swift`) so onboarding never runs again. `DashboardView` mirrors `current_weather.py`'s tile grid (SF Symbols instead of the web version's hand-drawn SVGs); tapping a tile opens `HistoryChartView`, which mirrors the web's 24h/7d/30d chart modal but with native Swift Charts instead of a hand-rolled SVG chart — `interpolationMethod(.catmullRom)` for the smoothing and `chartXSelection` for the crosshair/tooltip come for free instead of being hand-built like the JS version. The NWS forecast section from `current_weather.py` has not been ported yet (see `ios/README.md`).

`DashboardView` also shows an Air Quality tile (`AirQualityTileView`), mirroring `current_weather.py`'s — same AQI/PM2.5/risk-badge content, same tap-for-history-chart behavior, via a second `actor` (`Networking/AirQualityClient.swift`) that talks to Open-Meteo directly, mirroring `_air_quality.py`'s query params/response parsing exactly (including the same historical `past_days`-padded-and-trimmed windowing). Since Open-Meteo has no per-device data, this needs *a* location — the app uses the **station's own registered position on SenseCAP** (`SenseCAPClient.fetchDevicePosition()`, POST to `view_devices` + JSON body — mirrors `_device_position.py`, including the identical "no position on file" error message), matching the web dashboard, not the device's own location. (An earlier version used the phone's live CoreLocation position instead — `Models/LocationProvider.swift`, since removed — until the two platforms disagreeing on Air Quality numbers turned out to matter enough to fix; see git history if resurrecting a device-location option is ever wanted.) `HistoryChartView` was generalized to take a `ChartSource` (`.sensecap(measurementID:)` or `.airQuality(DevicePosition)`) so both tile kinds share one chart implementation — mirrors the web's `data-chart-source` tile attribute. `DashboardView.refreshAirQuality()` fetches concurrently with the SenseCAP readings (`async let`, not sequential) and never surfaces an error — no position on file, or an Open-Meteo failure, both just mean the tile doesn't render, mirroring `render_air_quality_tile()`'s silent-omission behavior on the web. The UV-risk and AQI-risk badges also got unified onto one shared `Severity` enum + `SeverityBadge` view (`Models/Severity.swift`, `Views/SeverityBadge.swift`) rather than each duplicating the same color logic — a refactor pulled out while adding the Air Quality tile.

The toolbar menu (⋯) also has an **Appearance** picker (`AppTheme`: Light/Dark/System — `Models/AppTheme.swift`), persisted via `@AppStorage("appTheme")`. The same key is read in `WeatherStationApp.swift` (`.preferredColorScheme(theme.colorScheme)`, applied once at the `WindowGroup` root so it covers onboarding and any sheet, not just `DashboardView`) and in `DashboardView.swift` (where the `Picker` lives) — `@AppStorage` keeps both in sync for free since they share one UserDefaults-backed value, no custom observable store needed the way `CredentialsStore` needed one for Keychain-backed values. `.system` maps to `colorScheme == nil` (defer to the device setting) and is the default.

## Requirements driving the design

- Raw data is pulled from the SenseCAP portal via the SenseCAP HTTP APIs (the exceptions: `current_weather.py`'s forecast section and Air Quality tile, which by necessity come from the National Weather Service and Open-Meteo respectively — see above; the *location* they use, however, is itself pulled from SenseCAP).
- Data is displayed in JSON format.
- All HTTP APIs documented at https://sensecap-docs.seeed.cc/device_data.html are to be implemented.
- An application ID and API key are read from a config file (do not hardcode credentials).
