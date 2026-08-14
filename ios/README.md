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
  `HistoryRange` presets).
- `Networking/` — `SenseCAPClient`, an `actor` that calls SenseCAP's
  `view_latest_telemetry_data` and `list_telemetry_data` directly over
  HTTPS with HTTP Basic auth (same as `apache/cgi-bin/_common.py`'s
  `fetch_sensecap`). `SenseCAPModels.swift` has `Codable` structs for the
  regularly-shaped `view_latest_telemetry_data` response;
  `list_telemetry_data`'s response is a heterogeneous tuple-of-arrays shape
  Codable can't express cleanly, so (like the Python backend) it's walked
  with `JSONSerialization` instead.
- `Formatting/UnitConversion.swift` — the same conversion constants as
  `apache/cgi-bin/_weather_readings.py` (°C→°F, Pa→mmHg, m/s→knots), plus
  `ReadingFormatter` for tile display strings and chart values.
- `Views/` — `OnboardingView`, `DashboardView` (tile grid, pull-to-refresh,
  5-minute auto-refresh matching SenseCAP's own update cadence),
  `TileView`, `HistoryChartView` (range picker + native Swift Charts line
  chart with Catmull-Rom smoothing and a built-in crosshair/tooltip via
  `chartXSelection`).

## Not yet implemented

- The National Weather Service forecast section that `current_weather.py`
  has — out of scope for this first version (it needs a location source,
  which the SenseCAP-only onboarding flow doesn't collect).
