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
  `_AQI_TIERS`), `DevicePosition` (the station's SenseCAP position — see
  below), `AppTheme` (Light/Dark/System — see "Display theme" below).
- `Networking/` — `SenseCAPClient`, an `actor` that calls SenseCAP's
  `view_latest_telemetry_data`, `list_telemetry_data`, and `view_devices`
  directly over HTTPS with HTTP Basic auth (mirrors `apache/cgi-bin/_common.py`'s
  `fetch_sensecap`; `view_devices` is a POST + JSON body rather than
  GET + query string, so it goes through a separate `postFetch()` helper —
  see `fetchDevicePosition()`, mirrors `_device_position.py`).
  `SenseCAPModels.swift` has `Codable` structs for the regularly-shaped
  `view_latest_telemetry_data` response; `list_telemetry_data`'s response is
  a heterogeneous tuple-of-arrays shape Codable can't express cleanly, so
  (like the Python backend) it's walked with `JSONSerialization` instead —
  same for `view_devices`. `AirQualityClient`, a second `actor`, talks to
  Open-Meteo directly the same way — mirrors `_air_quality.py`.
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
no per-device data the way SenseCAP does — this app uses the **station's
own registered position on SenseCAP** (`SenseCAPClient.fetchDeviceInfo()`,
the Device Management API's `view_devices`), the same source of truth the
web dashboard uses, rather than the phone's own location. No location
permission is needed as a result.

(An earlier version of this used the device's live CoreLocation position
instead, on the reasoning that AQI genuinely varies by where a person is
standing. In practice, having the iOS app and the web dashboard disagree on
Air Quality numbers for the same station was confusing enough to outweigh
that — see git history for `Models/LocationProvider.swift` if a
device-location option is ever wanted back, e.g. as a user-chosen toggle.)

No position on file for this device with SenseCAP, or an Open-Meteo error,
both degrade the same way as the web tile: the tile just doesn't appear,
silently, rather than showing an error (`DashboardView.refreshAirQuality()`
never surfaces one).

## Dashboard title

The title bar shows "SenseCAP Weather" as the large title, with the
device's name underneath in smaller text once it's known — SwiftUI's
`.navigationSubtitle(deviceName ?? "")` (iOS 26+), not a second line
squeezed into the title itself; an empty subtitle collapses cleanly with no
gap when the name isn't known yet. Conceptually mirrors `current_weather.py`'s
page title/heading (which, having no separate subtitle element in plain
HTML, instead spells it out as one "SenseCAP Weather - \<name\>" string).
The name comes from the same `view_devices` call as the station's position
(`SenseCAPClient.fetchDeviceInfo()` returns both in one `DeviceInfo`, same
record on SenseCAP's side — mirrors `_device_position.py`'s
`get_device_position()`/`get_device_name()` sharing one fetch+cache),
fetched as part of `refreshAirQuality()`'s existing 5-minute refresh cycle
rather than on every render. Unlike the Apache side, this app has no
on-disk cache (`_cache.py`'s 24h entry) — it relies on the same "fetch once
per refresh cycle, hold in `@State`" pattern already used for readings and
position, which serves the same "don't refetch per use" purpose. No name
on file just leaves the subtitle empty, same as a missing Air Quality tile
— `deviceName` is set as soon as the device info call succeeds so a later,
unrelated Open-Meteo failure doesn't blank out a subtitle the app already
has.

## Display theme

Toolbar menu (⋯) → **Appearance** → Light / Dark / System. Persisted via
`@AppStorage("appTheme")` — the same key is read in both
`WeatherStationApp.swift` (where `.preferredColorScheme(theme.colorScheme)`
is applied once at the window root, so it covers onboarding, the dashboard,
and sheets alike) and `DashboardView.swift` (where it's picked), and
`@AppStorage` keeps both in sync automatically since they share one
UserDefaults-backed value — no custom store needed, unlike credentials.
`AppTheme.system` maps to `colorScheme == nil`, which tells SwiftUI to defer
to the device's own appearance setting rather than forcing one; that's also
the default before the user ever picks anything.

## Not yet implemented

- The National Weather Service forecast section that `current_weather.py`
  has — out of scope for this first version (it would need its own location
  story worked out the same way Air Quality's was).
