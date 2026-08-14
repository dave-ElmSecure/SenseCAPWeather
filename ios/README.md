# iOS implementation

A native SwiftUI app for iPhone and iPad (iOS 26.0+) that implements the same
functionality as the Apache implementation's `current_weather.py` dashboard —
latest-reading tiles you tap for a smoothed history chart. Unlike the Apache
implementation, this app is its own independent platform target: it talks to
the SenseCAP API directly, with no server in between (see the root
[CLAUDE.md](../CLAUDE.md)'s "Planned architecture").

No third-party dependencies — only Apple frameworks (SwiftUI, Charts,
Security, Foundation), matching the rest of this repo's no-third-party-packages
approach.

## Setup

1. Install [XcodeGen](https://github.com/yonaskolb/XcodeGen) if you don't
   have it (`brew install xcodegen`) — `project.yml` is the source of truth
   for the Xcode project; regenerate after editing it:
   ```
   cd ios && xcodegen generate
   ```
   `WeatherStation.xcodeproj` is checked in too, so you can also just open it
   directly in Xcode without installing XcodeGen, as long as you aren't
   changing project structure/settings.
2. Open `WeatherStation.xcodeproj` and run on a simulator or device running
   iOS 26.0+.
3. On first launch, the app prompts for your device's EUI, SenseCAP
   Application ID, and API Key (same credentials as
   `apache/config/config.ini`'s `[sensecap]` section — from the SenseCAP
   Portal: *Security → Access API keys*). It verifies them with a live
   request before saving, then never asks again.

## Where credentials live

- Device EUI: `UserDefaults` (not a secret).
- Application ID / API Key: Keychain, via `Models/KeychainStore.swift` — a
  minimal wrapper around Security.framework, no third-party keychain library.

Use the toolbar menu (⋯) → "Change Device / Credentials" on the dashboard to
clear saved credentials and go through onboarding again.

## Layout

- `Models/` — `Credentials`/`CredentialsStore` (onboarding persistence),
  `KeychainStore` (Security.framework wrapper), `Measurement` (label/unit/SF
  Symbol per measurement_id + wind-compass/UV-risk helpers — mirrors
  `apache/cgi-bin/_measurements.py`), `Reading` (tile + chart-point models,
  `HistoryRange` presets), `Severity` (the good/warning/serious/critical
  badge tiers shared by UV Index and Air Quality), `AirQuality`
  (`AirQualityReading` + `AQIRisk` — mirrors `_air_quality.py`'s
  `_AQI_TIERS`), `LocationProvider` (one-shot CoreLocation fix — see below).
- `Networking/` — `SenseCAPClient`, an `actor` that calls SenseCAP's
  `view_latest_telemetry_data` and `list_telemetry_data` directly over
  HTTPS with HTTP Basic auth (same as `apache/cgi-bin/_common.py`'s
  `fetch_sensecap`). `SenseCAPModels.swift` has `Codable` structs for the
  regularly-shaped `view_latest_telemetry_data` response;
  `list_telemetry_data`'s response is a heterogeneous tuple-of-arrays shape
  Codable can't express cleanly, so (like the Python backend) it's walked
  with `JSONSerialization` instead. `AirQualityClient`, a second `actor`,
  talks to Open-Meteo directly the same way — mirrors `_air_quality.py`.
- `Formatting/UnitConversion.swift` — the same conversion constants as
  `apache/cgi-bin/_weather_readings.py` (°C→°F, Pa→mmHg, m/s→knots), plus
  `ReadingFormatter` for tile display strings and chart values.
- `Views/` — `OnboardingView`, `DashboardView` (tile grid, pull-to-refresh,
  5-minute auto-refresh matching SenseCAP's own update cadence),
  `TileView`, `AirQualityTileView`, `SeverityBadge` (shared risk-tier pill),
  `HistoryChartView` (range picker + native Swift Charts line chart with
  Catmull-Rom smoothing and a built-in crosshair/tooltip via
  `chartXSelection` — takes a `ChartSource` so it can plot either a
  SenseCAP measurement or the Air Quality tile with the same chart code).

## Air Quality tile

Mirrors `current_weather.py`'s Air Quality tile: current AQI, a risk badge
(Good/Moderate/Unhealthy for Sensitive Groups/Unhealthy/Very
Unhealthy/Hazardous), PM2.5, and — tap the tile — the same 24h/7d/30d
smoothed history chart as the other tiles, all from
[Open-Meteo](https://open-meteo.com/en/docs/air-quality-api) (free, no API
key). Unlike the SenseCAP tiles, this needs a location, and Open-Meteo has
no per-device data the way SenseCAP does — so this app uses the **device's
current location** via CoreLocation (one-shot `requestLocation()`, not
continuous tracking; see `Models/LocationProvider.swift`), prompting for
"When In Use" permission on first use. That's a deliberate difference from
the web dashboard, which uses the *station's* fixed coordinates
(`config.ini`'s `[location]`) — arguably more correct for air quality
specifically, since AQI genuinely varies by where the person is standing,
unlike the SenseCAP tiles which describe the station's own sensor readings.
Denied permission, no fix, or an Open-Meteo error all degrade the same
way as the web tile: the tile just doesn't appear, silently, rather than
showing an error (`DashboardView.refreshAirQuality()` never surfaces one).

## Not yet implemented

- The National Weather Service forecast section that `current_weather.py`
  has — out of scope for this first version (it would need its own location
  story worked out the same way Air Quality's was).
