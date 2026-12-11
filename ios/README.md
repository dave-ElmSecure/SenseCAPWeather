# iOS implementation

A native SwiftUI app for iPhone and iPad (iOS 26.0+) that implements the same
functionality as the Apache implementation's `current_weather.py` dashboard —
latest-reading tiles you tap for a smoothed history chart, and (swipe left)
the same NWS forecast that page shows below its tiles. Unlike the Apache
implementation, this app is its own independent platform target: it talks to
the SenseCAP API directly, with no server in between (see the root
[CLAUDE.md](../CLAUDE.md)'s "Architecture").

No third-party dependencies — only Apple frameworks (SwiftUI, Charts,
Security, Foundation), matching this repo's no-third-party-packages
approach (the Android app is the one platform that deliberately uses
third-party libraries; see [android/README.md](../android/README.md)) —
**with one deliberate, documented exception**: Espressif's
`ESPProvision` Swift Package (see root [CLAUDE.md](../CLAUDE.md)'s iOS
section), used only by `Networking/IndicatorProvisioningClient.swift` to
pair with a SenseCAP Indicator over BLE from the Settings screen's "Add
SenseCAP Indicator" row (see "Settings screen" below and
[indicator/README.md](../indicator/README.md)'s "Credential
provisioning").

## Setup

1. Install [XcodeGen](https://github.com/yonaskolb/XcodeGen) if you don't
   have it (`brew install xcodegen`) — `project.yml` is the source of truth
   for the Xcode project (it now defines both this app's target and the
   embedded Apple Watch companion's — see "Apple Watch companion" below);
   regenerate after editing it:
   ```
   cd ios && xcodegen generate
   ```
   `SenseCAP_Weather.xcodeproj` is checked in too, so you can also just open
   it directly in Xcode without installing XcodeGen, as long as you aren't
   changing project structure/settings.
2. Open `SenseCAP_Weather.xcodeproj` and run on a simulator or device running
   iOS 26.0+.
3. On first launch, the app shows a welcome guide (`Views/SetupGuideView.swift`)
   explaining where to find each credential, then prompts for your device's EUI, SenseCAP
   Application ID, and API Key (same credentials as
   `apache/config/config.ini`'s `[sensecap]` section — from the SenseCAP
   Portal: *Security → Access API keys*). It verifies them with a live
   request before saving, then never asks again. The guide is shown once
   (`hasSeenSetupGuide` in UserDefaults); the credentials form's "How do I
   find these?" link reopens it as a sheet. User-facing setup and feature
   notes are in the repo's [USING.md](../USING.md).

## Signing and deployment

Builds reach real devices as **ad-hoc distribution** builds, signed manually
rather than by Xcode's automatic signing:

| Setting | Value |
| --- | --- |
| Style | `CODE_SIGN_STYLE = Manual` |
| Team | `439DFSB44F` (paid Apple Developer Program membership) |
| Profile | "First Provisioning Profile" — wildcard `439DFSB44F.*`, ad hoc (`get-task-allow: false`), a fixed list of registered devices |
| Identity | `iPhone Distribution` on device; the Simulator signs against no team |

Every one of those lives in `project.yml`, along with the project-level build
settings and the `SenseCAP_Weather` scheme (whose Run action uses **Release**
and launches **without** the debugger attached, so a run installs the app the
way a real build behaves). **Change them there, never in Xcode's Signing &
Capabilities tab** — `xcodegen generate` rewrites `SenseCAP_Weather.xcodeproj`
wholesale, so anything set only in Xcode is silently reverted to automatic
signing the next time anyone regenerates. That is exactly what happened once
already: the settings were made in Xcode, and only the checked-in `.xcodeproj`
carried them.

Two consequences worth knowing:

- **Apps stop launching when the profile expires.** An ad-hoc profile is good
  for a year from issue; after that, installed builds refuse to launch until
  a build signed with a fresh profile is installed. Check with:
  ```
  security cms -D -i ~/Library/Developer/Xcode/UserData/Provisioning\ Profiles/<uuid>.mobileprovision
  ```
- **A new device needs a new profile.** The device list is baked into the
  profile at issue time, so a replacement phone or watch can't install an
  existing build until the profile is regenerated with that device added.

The Simulator-only paths (the test suites) need none of this: the
device-specific settings are SDK-conditional (`[sdk=iphoneos*]` /
`[sdk=watchos*]`), so Simulator builds sign against no team at all.

## App Store and TestFlight

The project is set up for App Store Connect builds (TestFlight and the App
Store) alongside the ad-hoc builds above; nothing about day-to-day signing
changes. One App Store Connect app record covers the iOS app, its watch app
and both widget extensions, all under bundle ID
`org.davemercer.sensecap-weather.ios` (the watch app and widgets are
`.ios.watchkitapp`, `.ios.widgets` and `.ios.watchkitapp.widgets`). The Mac
app is a separate record with its own ID,
`org.davemercer.sensecap-weather.mac`, so the two don't share one record
(no universal purchase). The keychain access group
the iOS targets share keeps its original name,
`org.davemercer.sensecap-weather.shared`, so credentials saved before the
iOS ID changed are still found.

What's in place:

- **Distribution signing.** `ExportOptions-AppStore.plist` exports with
  method `app-store-connect` and automatic signing: the archive is signed
  ad hoc as usual, and the export re-signs every bundle with the Apple
  Distribution certificate and App Store provisioning profiles that Xcode
  creates for each bundle ID on first use (needs your Apple ID signed in
  under Xcode → Settings → Accounts, and `-allowProvisioningUpdates`).
- **Privacy manifest.** `Privacy/PrivacyInfo.xcprivacy` is built into all
  four shipping targets: no tracking, no data collected, and UserDefaults
  declared with reason `CA92.1` (the app's own settings), the only
  required-reason API the code uses. Re-check it if code starts reading
  file timestamps, system uptime or free disk space.
  SwiftProtobuf ships its own manifest; ESPProvision needs none.
- **Camera purpose string.** `NSCameraUsageDescription` is declared (and
  translated) even though the app never uses the camera: ESPProvision's
  unused QR-code scanner links AVFoundation's camera APIs, and App Store
  Connect rejects an upload that does that without the key (ITMS-90683).
  The prompt can never appear, since nothing starts the scanner.
- Store-ready icons (1024 px, no alpha), all four iPad orientations (needed
  for iPad multitasking), translated name and permission prompts, and
  version `1.0.0` build `1`.

To upload both apps to TestFlight in one go, run
`bash scripts/testflight/upload_to_testflight.sh` (see
[its README](../scripts/testflight/README.md)); it picks a new build number
each time. To make a build by hand (Xcode's Product → Archive, then
Distribute App → App Store Connect, does the same):
```
xcodebuild -project ios/SenseCAP_Weather.xcodeproj -scheme SenseCAP_Weather \
  -configuration Release -destination 'generic/platform=iOS' \
  -archivePath build/SenseCAP_Weather-iOS.xcarchive archive
xcodebuild -exportArchive -archivePath build/SenseCAP_Weather-iOS.xcarchive \
  -exportOptionsPlist ios/ExportOptions-AppStore.plist \
  -exportPath build/AppStore-iOS -allowProvisioningUpdates
```
Then upload `build/AppStore-iOS/SenseCAP Weather.ipa` with Apple's
Transporter app, or set `destination` to `upload` in the export options to
send it straight to App Store Connect. Every upload needs a new build
number: raise `CURRENT_PROJECT_VERSION` in `project.yml` (all targets
together; it feeds every Info.plist's `CFBundleVersion`) and regenerate.

Still to do in App Store Connect, which needs your account:

- **Create the app record** for bundle ID
  `org.davemercer.sensecap-weather.ios` (register the four App IDs above
  first if the export can't), with a privacy policy URL, which every app
  needs.
- **App Privacy:** "Data Not Collected" matches the manifest. The app sends
  the station's or your location to the NWS and Open-Meteo to fetch
  forecasts, but nothing reaches a server of ours; confirm you're happy
  with that answer.
- **Export compliance:** `ITSAppUsesNonExemptEncryption` is deliberately
  not set, so App Store Connect asks for each build. Besides HTTPS, the
  BLE pairing session with the Indicator is encrypted by ESPProvision
  (Curve25519 key exchange and AES), so answer this yourself rather than
  have it hard-coded; once decided, the key can go in `project.yml`.
- **App Review notes:** the app does nothing without SenseCAP credentials,
  so give the reviewers a working device EUI, Application ID and API key
  (a read-only key if you can), and say the Indicator pairing needs
  hardware.
- **Screenshots** for iPhone, iPad and Apple Watch (made by
  `scripts/app_store_screenshots/take_screenshots.sh`; see its README), the description,
  keywords, age rating and category (Weather).
- **The name:** "SenseCAP" is Seeed Studio's brand, which App Review can
  question (guideline 5.2); be ready to show permission, or rename the
  store listing.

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
  (`AirQualityReading` + `AQIRisk` + `AQIForecast` — mirrors `_air_quality.py`'s
  `_AQI_TIERS`/`get_air_quality_forecast()`/`nearest_hourly_aqi()`),
  `DevicePosition` (the station's SenseCAP position — see below), `Forecast`
  (`HourlyForecastPeriod`/`DailyForecastPeriod`/`WeatherIconKey` — mirrors
  `_forecast.py`, see "Forecast" below), `LocationProvider` (one-shot
  CoreLocation fix for LocalForecastView — see "Local forecast" below),
  `AppTheme` (Light/Dark/System — see "Display theme" below).
- `Networking/` — `SenseCAPClient`, an `actor` that calls SenseCAP's
  `view_latest_telemetry_data`, `list_telemetry_data`, and `view_devices`
  directly over HTTPS with HTTP Basic auth (mirrors `apache/cgi-bin/_common.py`'s
  `fetch_sensecap`; `view_devices` is a POST + JSON body rather than
  GET + query string, so it goes through a separate `postFetch()` helper —
  see `fetchDeviceInfo()`, mirrors `_device_position.py`).
  `SenseCAPModels.swift` has `Codable` structs for the regularly-shaped
  `view_latest_telemetry_data` response; `list_telemetry_data`'s response is
  a heterogeneous tuple-of-arrays shape Codable can't express cleanly, so
  (like the Python backend) it's walked with `JSONSerialization` instead —
  same for `view_devices`. `AirQualityClient`, a second `actor`, talks to
  Open-Meteo directly the same way — mirrors `_air_quality.py`. `NWSClient`,
  a third `actor`, talks to `api.weather.gov` the same way — mirrors
  `_forecast.py` — but it's US-only (see "Forecast" below), so callers use
  `ForecastService` instead: it wraps `NWSClient` with `OpenMeteoForecastClient`
  (a fourth `actor`, Open-Meteo's global forecast API — no Python-side
  equivalent, since the web dashboard has no non-US fallback) as a fallback
  for any location or outage NWS can't cover.
- `Formatting/UnitConversion.swift` — the same conversion constants as
  `apache/cgi-bin/_weather_readings.py` (°C→°F, Pa→mmHg, m/s→knots), plus
  `ReadingFormatter` for tile display strings and chart values.
- `Connectivity/WatchConnectivityManager.swift` — pushes this app's saved
  credentials to the paired Apple Watch app over `WatchConnectivity`
  whenever they change (see "Apple Watch companion" below).
- `Views/` — `NWSAlertViews` (the NWS alert banners and detail sheet — see
  "NWS alerts" below), `OnboardingView`, `HomeView` (the swipeable three-page pager —
  see "Forecast" and "Local forecast" below), `DashboardView` (tile grid,
  pull-to-refresh, 5-minute auto-refresh matching SenseCAP's own update
  cadence), `TileView`, `AirQualityTileView`, `SeverityBadge` (shared
  risk-tier pill), `HistoryChartView` (range picker, a Min/Max readout for the plotted
  range, and a native Swift Charts
  line chart with Catmull-Rom smoothing and a built-in crosshair/tooltip via
  `chartXSelection` — takes a `ChartSource` so it can plot either a
  SenseCAP measurement or the Air Quality tile with the same chart code),
  `ForecastView` (station-position forecast — see "Forecast" below),
  `LocalForecastView` (device-position forecast — see "Local forecast"
  below; both go through `ForecastService`, NWS with an Open-Meteo
  fallback), `ForecastCards.swift` (the 7-Day Forecast grid / day-detail
  sheet views both forecast screens share).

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

## Rain Accumulation tile

Mirrors `current_weather.py`'s equivalent tile (see apache/README.md's
"Rain Accumulation" section for the full reasoning): SenseCAP's Rain
Accumulation measurement (`4213`) is a running total *since the station
was last reset*, not scoped to any window, so `SenseCAPClient.fetchLatestReadings()`
replaces its raw value with a computed **rolling 24-hour total** before
this app ever displays it — one extra `fetchHistory(measurementID: "4213", range: .day)`
call, summed via `RainAccumulation.rollingTotal(from:)`
(`Models/RainAccumulation.swift`), which sums only the non-negative
increase between consecutive history points so a station reset mid-window
can't read as negative rainfall. The tile's label is "Rain (Last 24h)",
not "Rain Accumulation" (see `MeasurementInfo.all`'s `"4213"` entry), so
it reads correctly on its own. Both rain tiles — this one and Rainfall
(hourly) — always render with exactly one decimal place (see
`ReadingFormatter.displayString`'s `"4113", "4213"` case) rather than
`formatValue`'s significant-digits treatment, since a rain figure is a sum
of 0.254 mm tipping-bucket increments and would otherwise show a tail of
digits ("3.048 mm") that reads as precision the measurement doesn't have. If that extra history fetch fails, the
reading is simply omitted from the result that refresh cycle — same
degrade-by-omission approach as the Air Quality tile above — rather than
falling back to SenseCAP's misleading raw value.

### The Rain Accumulation chart

Tapping that tile has the same problem to solve, and solves it the same way.
Every other measurement charts the values SenseCAP reports; `4213` would
chart as a line that only ever climbs, at a magnitude and baseline unrelated
to the tile it was opened from. So each plotted point is instead **the rain
that fell in the 24 hours ending at that point** —
`RainAccumulation.trailingTotals(from:window:displayStart:)`, applied in
`HistoryChartView.load()`. Every point then answers the same question the
tile does, just asked at that point's own moment rather than at "now", and
the newest point equals the tile's own figure. This applies to all three
ranges: on "1 Week" and "1 Month" the line shows how the last-24h figure
moved over those days, not a total that only accumulates.

Two details worth knowing:

- **The fetch reaches back further than the chart plots.** The leftmost
  point needs a full 24 hours of readings behind it too, so the load passes
  `fetchHistory(measurementID:range:leadInSeconds:)` a lead-in of
  `RainAccumulation.trailingWindowSeconds` — a "1 Month" chart fetches 31
  days — and `trailingTotals` drops those lead-in points. The record-count
  cap is scaled by the same proportion so the lead-in can't crowd out the
  range's own points.
- **Each window's total is computed against a reset-safe cumulative**, not by
  subtracting two raw readings (a raw subtraction across a station reset
  would report *negative* rainfall), and it baselines on the first reading
  *inside* each window — the same convention `rollingTotal(from:)` uses,
  which is what keeps the newest point equal to the tile. Where the history
  doesn't reach a full window back, the total is computed from whatever is
  there, under-reporting rather than counting the raw accumulator as rain.

The chart's y-axis is anchored at 0 for this measurement (see
`paddedYDomain`): rainfall is a quantity, not a level, so the filled area
under the line should be read against zero.

**Total for the period shown.** Under Min/Max, a "Total for period shown"
row gives the rain that fell across exactly what the chart is displaying:
the whole selected range, or the zoomed-in window. It's recomputed on every
pinch, zoom button and scroll (`visibleRainTotal`). The plotted trailing-24h
points can't give that figure, because their windows overlap. So the view
also keeps the raw readings it fetched (`rawRainPoints`), and
`RainAccumulation.total(from:in:)` applies `rollingTotal(from:)` to just the
ones inside the visible window, following the same rules as the tile.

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

## Forecast

`SenseCAP_WeatherApp` shows `HomeView` once onboarding is done — a
horizontally swipeable three-page `TabView(.page)` pager: the tile
dashboard first, then (swipe left) `ForecastView`, then (swipe left again)
`LocalForecastView` — see "Local forecast" below for the third page. On
`current_weather.py` the forecast is a section below the tiles on the same
page; there's no room for that on an iPhone screen, so here it's a swipe
away instead of a section — each page keeps its own `NavigationStack`/title,
the same way `DashboardView` was already structured before `HomeView`
wrapped it in a pager. Its title bar shows a `deviceName`-sourced "at \<name\>" subtitle
below "Forecast", the same `DeviceInfo.name` (via `fetchDeviceInfo()`)
`DashboardView` shows below "SenseCAP Weather" — fetched independently
here since the two pager pages are siblings, not parent/child, but the
same `.navigationSubtitle(...)` empty-string-collapses-cleanly approach.

Unlike `render_forecast_section()` on the web (a standing 24-Hour Forecast
row above the 7-Day Forecast, both always visible), `ForecastView` shows
only the 7-day grid — daily cards (day name, icon, high/low, short
description) in a `LazyVGrid` with `.adaptive` columns, same as the web's
`.daily-grid`. **Tapping a day's card opens that day's own 24-hour
breakdown in a sheet** (`DayHourlyForecastView`, styled like
`HistoryChartView`'s modal — a `NavigationStack` with an inline title and a
"Done" button), reusing `HourForecastCard`'s layout (time, icon,
temperature, precipitation chance) for that day's own hours. The hourly
data behind that sheet comes from the same `ForecastService.fetchHourly()`
call `load()` already makes — just widened to `hours: 24 * 7` instead of
the default 24, so tapping any of the 7 days can find its hours without a
second network round trip; `hourlyPeriods(for:)` filters that array down
to the tapped day via `Calendar.isDate(_:inSameDayAs:)`. A source's own
hourly forecast horizon can be shorter than its 7-day outlook, so a day
near the end of the week may have no hourly data at all — tapping one of
those shows an alert ("No Forecast Available") instead of an empty sheet.

`ForecastView`/`LocalForecastView` both go through `Networking/ForecastService.swift`
rather than calling `NWSClient` directly — **NWS (`api.weather.gov`) only
covers the US** (mirrors `_forecast.py`'s same limitation), so
`ForecastService.fetchHourly()`/`fetchDaily()` try `NWSClient` first and
fall back to `OpenMeteoForecastClient` (Open-Meteo's global forecast API,
free, no API key — same host `AirQualityClient` already talks to, just a
different endpoint) for any failure other than cancellation: an
out-of-coverage location, but just as usefully an NWS outage, since
Open-Meteo is a fully independent service. `NWSClient.fetchHourly()`/`fetchDaily()`
mirror `get_hourly_forecast()`/`get_daily_forecast()` in `_forecast.py`
exactly, including the day/night period-pairing logic for daily highs/lows
and the `shortForecast`-keyword-to-icon mapping (`WeatherIconKey.forCondition()`
mirrors `_condition_icon()`, mapped onto SF Symbols instead of the web's
hand-drawn SVGs); `OpenMeteoForecastClient` builds the same
`HourlyForecastPeriod`/`DailyForecastPeriod` models from Open-Meteo's own
numeric WMO weather-code vocabulary instead (`WeatherIconKey.forWMOCode()`,
a parallel mapping alongside `forCondition()` since Open-Meteo has no
free-text condition string to match keywords against). Both calls need the
station's position, resolved via `SenseCAPClient.fetchDeviceInfo()` the
same way `DashboardView`'s Air Quality tile does — `ForecastView` fetches
its own copy independently rather than sharing `DashboardView`'s, since the
two are sibling pages, not parent/child.

Each card — daily and hourly alike — also shows an AQI figure where
Open-Meteo's forecast covers that period, from
`AirQualityClient.fetchForecast()` (mirrors `get_air_quality_forecast()`)
— fetched in its own `try?` alongside the NWS calls so an Open-Meteo
failure degrades to "no AQI figures" rather than taking down the whole
forecast screen, matching `render_forecast_section()`'s same isolation on
the web. `AQIForecast.nearestHourlyAQI()`/`dailyAQI()`
(`Models/AirQuality.swift`) mirror `nearest_hourly_aqi()`'s tolerance-based
lookup for the hourly cards and the local-calendar-date bucketing for the
daily cards — using the device's current timezone (`TimeZone.current`)
rather than a configured `tz_name`, since this app has no equivalent of
`config.ini`'s `[display]` timezone setting. Open-Meteo's shorter forecast
horizon (~4-5 days) than NWS's 7-day one means the last day or two
legitimately has no AQI badge — the cards just omit it, not a placeholder,
same as the web.

## Local forecast

Third page of the pager, `LocalForecastView` — the same 7-day grid /
tap-a-day-for-its-24-hours layout as `ForecastView` (both screens' card
views live in `Views/ForecastCards.swift`, shared rather than duplicated),
but sourced from **the phone's own current location** instead of the
station's SenseCAP position. This is the one place in the app that asks
CoreLocation for a coordinate — the dashboard's Air Quality tile
deliberately uses the SenseCAP position instead (see "Air Quality tile"
above), so this page's CoreLocation use is scoped narrowly to itself rather
than reintroduced app-wide. Since a phone can obviously be somewhere NWS
doesn't cover (see "Forecast" above), this page is exactly why
`ForecastService`'s Open-Meteo fallback exists — `ForecastView`'s
station position is far more likely to already be a US address, but
`LocalForecastView`'s live coordinate has no such guarantee.

`Models/LocationProvider.swift` (`@Observable`, wraps `CLLocationManager`)
requests one location fix per refresh — not a continuous stream, since a
forecast only needs "where are we right now," not live tracking. It
requests when-in-use authorization the first time it's asked
(`NSLocationWhenInUseUsageDescription` in `project.yml`) and waits briefly
for the system prompt to be answered; a denial surfaces as the same
"Forecast unavailable: ..." banner `ForecastView` shows for a SenseCAP
fetch failure, just with location-specific wording
(`LocationProvider.LocationError`). macOS has no `CLAuthorizationStatus
.authorizedWhenInUse` case — no foreground/background distinction there the
way there is on iOS, so a granted request always lands on
`.authorizedAlways` instead — but `LocationProvider.swift` stays
byte-for-byte identical with its macOS counterpart anyway: the platform
difference is handled with a `#if os(macOS)` branch inside the one shared
file, rather than the two copies diverging.

## Settings screen

The dashboard's ellipsis (⋯) toolbar button opens `SettingsView.swift`'s
`SettingsView` — a sheet whose top-level page is just a short list of
`NavigationLink`s (**Appearance**, **Units**) plus the destructive "Change
Device / Credentials" action, rather than the single flat `Menu` an earlier
version crammed all of that into (four `Picker`s and a destructive button
in one dropdown got unwieldy once Temperature/Pressure/Wind Speed joined
Appearance there). Tapping **Appearance** or **Units** pushes a dedicated
page for just that concern; see their own sections below. "Change Device /
Credentials" dismisses this sheet first, then sets the `showingResetConfirmation`
binding DashboardView passed in — that confirmationDialog is declared on
DashboardView itself (not SettingsView), since it needs to still be visible
once this sheet has closed.

A third row, "Add SenseCAP Indicator," presents `AddIndicatorView.swift`
— a sheet that scans for a SenseCAP Indicator advertising over BLE in
provisioning mode and pairs with it, pushing this app's saved SenseCAP
credentials plus a Wi-Fi network/password the user enters. See
[indicator/README.md](../indicator/README.md)'s "Credential provisioning"
for the full design and the device-side counterpart to
`IndicatorProvisioningClient.swift`.

## Display theme

Toolbar (⋯) → **Settings** sheet → **Appearance** → Light / Dark / System.
`SettingsView.swift` (below) is the settings sheet's top-level page — a
`List` of `NavigationLink`s, one of which opens `AppearanceSettingsView`,
a single `.inline`-styled Picker rendered as tappable checkmark rows.
Persisted via `@AppStorage("appTheme")` — the same key is read in both
`SenseCAP_WeatherApp.swift` (where `.preferredColorScheme(theme.colorScheme)`
is applied once at the window root, so it covers onboarding, the dashboard,
and sheets alike) and `AppearanceSettingsView` (where it's picked), and
`@AppStorage` keeps both in sync automatically since they share one
UserDefaults-backed value — no custom store needed, unlike credentials.
`AppTheme.system` maps to `colorScheme == nil`, which tells SwiftUI to defer
to the device's own appearance setting rather than forcing one; that's also
the default before the user ever picks anything.

`SenseCAP_WeatherApp.swift` also gives the whole hierarchy `.id(theme)`.
Without it, picking a theme that fights the device's actual system setting
(e.g. Light while the device itself is in Dark Mode) looked right immediately
after choosing it (a fresh launch with the theme already set works fine),
but switching *while already running* left `HomeView`'s `TabView(.page)`
chrome — status bar, the nav bar's large-title text, the page background,
the page-control dots — stuck on the device's real appearance, because that
chrome is UIKit-native (`TabView(.page)` is backed by `UIPageViewController`)
and reads the actual trait collection rather than SwiftUI's environment;
meanwhile purely SwiftUI-drawn content (tile backgrounds) updated correctly
right away, since it reads `colorScheme` from the environment directly. Confirmed
with `UIWindow.overrideUserInterfaceStyle` set directly (the textbook fix for
this class of bug) that the trait collection *was* being updated correctly
but the already-rendered UIKit views simply weren't redrawing from it, even
after forcing a relayout — so `.id(theme)` sidesteps the whole problem by
having SwiftUI tear down and rebuild every hosting controller from scratch
on a theme change, the same clean-slate path a fresh launch already took.

## Tile order

Settings → **Tile Order** (`TileOrderSettingsView`, in `SettingsView.swift`)
lists the dashboard's tiles, Air Quality included, with drag handles (the
list is held in edit mode so they're always showing) and a switch on each
row to show or hide that tile. Each change is saved at once, the order to
`@AppStorage(TileOrder.storageKey)` (`"tileOrder"`) and the hidden tiles to
`@AppStorage(TileOrder.hiddenStorageKey)` (`"hiddenTiles"`, comma-joined
IDs). DashboardView reads the same keys, so the grid behind the sheet
rearranges as you go, and both survive relaunches. A hidden tile stays
listed and keeps its place, so switching it back on returns it where it
was. **Reset to Default** restores the default order and shows every tile.

`Models/TileOrder.swift` holds the rules: the saved value is the tile IDs
(measurement_ids, plus `"air_quality"`) joined by commas; tiles are shown
in saved order, and any tile not in it (nothing saved yet, or a measurement
the station started reporting later) follows in the default order
(`MeasurementInfo.sortKey`, Air Quality last). Rearranging keeps saved IDs
for tiles that aren't on screen at the moment, so a tile that's briefly
missing (e.g. Air Quality while Open-Meteo is down) comes back in its chosen
place. The order is per device — it isn't shared with the watch, the
Indicator, or the web page, which keep the default order.

## Trends and feels-like

The Temperature and Barometric Pressure tiles carry a third line under
their 24-hour low/high: the change over the last 3 hours, with an arrow
(`arrow.up.right` / `arrow.down.right` / `arrow.right`), e.g. "↗ +1.2 hPa in
3h". Three hours is the WMO's standard "pressure tendency" window, and a
falling barometer is the classic home-station forecasting signal.
`Models/Trend.swift` compares the newest reading with the one closest to 3
hours before it. That reading must be within 45 minutes of the 3-hour mark,
or no line is shown, so a gap in the history can't pass a 6-hour change off
as a 3-hour one. A change under 0.5 °C or 70 Pa (0.7 hPa) counts as steady.
Both ends are converted to the user's units before subtracting, so a
temperature change has no +32 offset. inHg gets two decimals, everything
else one, and a change that rounds to zero shows no sign. The trend comes
from the same all-measurements 24-hour history request the low/high line
already makes (`SenseCAPClient.fetchDailySummary()` returns both), so it
costs no extra requests.

The Temperature tile also shows "Feels like 41 °F" when it's cold and
windy or hot and humid. `Models/FeelsLike.swift` uses the National Weather
Service formulas: wind chill at or below 50 °F with wind of at least 3 mph,
and the heat index (Rothfusz regression with NWS's adjustments) at or above
80 °F. It uses the station's own humidity and wind, and the line is left
out when it would differ from the actual temperature by less than 1 °F.

## Station warnings

An orange banner above the tiles warns when the station has a problem.
`Models/StationStatus.swift`'s `StationHealth.warnings()` decides which
warnings apply:

- **No new readings.** The newest reading is older than 30 minutes, or 3
  report intervals if the station reports less often than every 10
  minutes. The banner says when the last reading arrived and how long ago.
  It's re-checked every minute (a `TimelineView`), so it appears even while
  every fetch is failing.
- **Offline.** SenseCAP reports the station offline. This shows only when
  the readings aren't already stale, so the two never both appear.
- **Battery low.** SenseCAP flags the battery low, with the percentage when
  it's known.

The online, battery and report-interval values come from SenseCAP's
`view_device_running_status` (`SenseCAPClient.fetchStationStatus()`),
fetched alongside the readings on each refresh. If that request fails, the
staleness check still works, because it needs only the readings.

## NWS alerts

Below the station warnings, each National Weather Service alert in force
at the station's SenseCAP position (watches, warnings, advisories,
statements) gets a banner. A coloured edge shows its severity: purple
Extreme, red Severe, orange Moderate, yellow Minor, grey Unknown. The
banner gives the event name and when it ends; tapping it opens a sheet
with the headline, start and end times, the area, the full description,
"What to do", and the issuing office. It mirrors the web dashboard's
banners (see [apache/README.md](../apache/README.md)'s "NWS alerts").

- `Networking/NWSAlertsClient.swift` asks
  `https://api.weather.gov/alerts/active?point=<lat>,<lon>&status=actual`
  (free, no key, the same User-Agent as `NWSClient`), with the point
  rounded to 4 decimal places.
- `Models/NWSAlert.swift`'s `NWSAlert.normalize()` applies the rules every
  platform shares: cancellations, alerts with no event name, and alerts
  already past their end (`ends`, else `expires`) are dropped; repeats of
  the same event and headline count once; the rest are sorted most severe
  first, then by start time. `NWSAlert.reflow()` joins NWS's hard-wrapped
  text back into paragraphs.
- `Views/NWSAlertViews.swift` has the banner, the section and the detail sheet.

The dashboard fetches the station's position once per refresh
(`refreshPositionDependents()`), then checks the alerts and the Air Quality
tile side by side. NWS covers the US only: a position outside it (NWS
answers HTTP 400) simply has no alerts. Any other failure keeps the banners
already shown and adds a grey "Couldn't check National Weather Service
alerts" line, so a missing banner is never mistaken for "no alerts".

## Unit preferences

Toolbar (⋯) → **Settings** sheet → **Units** → **Temperature** / **Pressure**
/ **Wind Speed** sections, each an `.inline`-styled Picker (same
`SettingsView.swift`/`UnitsSettingsView` this sheet uses for Appearance
above) for that category's options (Celsius/Fahrenheit; inHg/mmHg/hPa;
m/s/knots/mph/km-h/smoots-per-fortnight — yes, really, `SpeedUnit.smootsPerFortnight`
is a real case, see its doc comment). Defined in `Formatting/UnitPreferences.swift`
(`TemperatureUnit`/`PressureUnit`/`SpeedUnit` enums, each with a `convert(...)`
method plus a `label`/`symbol`) and persisted via `@AppStorage` under the
three `UnitPreferenceKeys` — same same-key-multiple-declarations pattern as
`appTheme` above: `UnitsSettingsView` (where they're picked), `TileView.swift`
and `HistoryChartView.swift` (where they're read to format a value), and
`SenseCAP_WeatherApp.swift` (to push to the watch — see "Apple Watch companion"
below) all declare their own `@AppStorage` for the same keys and stay in
sync automatically.

Unlike the old fixed-unit behavior, `Reading`/`HistoryPoint` now carry
SenseCAP's *raw* value — `SenseCAPClient` no longer converts at fetch time.
Conversion happens at render time instead (`TileView.display`,
`HistoryChartView.convertedPoints`), via `ReadingFormatter.displayString(...)`/
`chartValue(...)`, both parameterized by a `UnitPreferences` argument rather
than hardcoded to one unit per measurement. This is what makes picking a
new unit take effect immediately, everywhere it's shown, with no re-fetch —
`@AppStorage` invalidates every view reading that key, and each recomputes
its formatted value from the raw one already in memory.

Mirrors `apache/cgi-bin/_weather_readings.py`'s equivalent
(`format_reading()`/`convert_value()`, parameterized by
`_unit_preferences.py`'s cookie-backed `units` dict) and both
`macos/SenseCAP_Weather/Formatting/UnitPreferences.swift` and
`SenseCAP_Weather Watch App/Formatting/UnitPreferences.swift` (same option
sets, same conversion math, same `@AppStorage` keys) — watchOS's copy has
no picker UI of its own, though; see the watch app's own README's "Unit
preferences" section for how it gets its values instead.

The same Temperature/Wind Speed preferences also apply to the NWS/
Open-Meteo forecast (ForecastView/LocalForecastView, via ForecastCards.swift)
— Barometric Pressure isn't part of a weather forecast, so only two of the
three categories are relevant there. `Models/Forecast.swift`'s
`ForecastUnitConversion` does the conversion, mirroring
`apache/cgi-bin/_forecast.py`'s `_convert_forecast_temperature()`/
`_convert_wind_text()`: both `NWSClient` and `OpenMeteoForecastClient`
always report temperature in °F and wind as free text in mph (see
`HourlyForecastPeriod`/`DailyForecastPeriod`'s doc comments) regardless of
what's selected, so conversion happens at render time in `HourForecastCard`/
`DayForecastCard` — same render-time-not-fetch-time reasoning as the
SenseCAP tiles above. Wind is the trickier of the two: NWS/Open-Meteo
report it as free text, not a clean number ("10 mph", or a range like
"5 to 10 mph"), so `convertWindText(_:to:)` uses a `Regex` to pull out each
number, convert it, and rebuild the same shape with the new numbers/unit
suffix — skipped entirely (returning the source text verbatim) when mph is
what's already selected, to avoid a pointless lossy round-trip.

## Apple Watch companion

`project.yml` also defines a second target, `SenseCAP_Weather Watch App`
(`platform: watchOS`), embedded in this app (`dependencies: [{ target:
SenseCAP_Weather Watch App, embed: true }]`) so installing this app on a
device installs the paired watch app with it. Its source lives right next
to this app's own, in the sibling `SenseCAP_Weather Watch App/` directory
(Apple's traditional layout for a watch companion target) — see
[its README](<SenseCAP_Weather Watch App/README.md>) for its own
architecture, and that file's "Embedded target" section for why both apps'
code lives here under `ios/` even though each has its own target. The one
piece of this app that exists specifically for that companion:
`Connectivity/WatchConnectivityManager.swift` (above) pushes this app's
saved credentials to the watch over `WatchConnectivity` whenever
`CredentialsStore`'s credentials change, since the watch app has no
onboarding UI of its own — see the watch app's README's "Pairing" for the
full mechanism.

## Station cards

Below the tile grid, the dashboard shows five cards — the same set, and the
same maths, as `apache/cgi-bin/current_weather.py`'s (see
[apache/README.md](../apache/README.md)'s "Sun & Moon, Derived, Records, Wind
Rose and Radar"). Each card is left out when it has nothing to show (no
station position, no wind data yet, and so on). The views are in
`Views/StationCards.swift` and `Views/RadarCard.swift`.

- **Sun & Moon** (`Models/Astronomy.swift`) — sunrise, sunset, day length,
  moonrise, moonset, the moon's phase and illumination (drawn as a lit disc),
  and the next full and new moon. It's computed on-device for the station's
  SenseCAP position, using the Astronomical Almanac's low-precision Sun and
  Moon series, which lands rise and set times within a minute or two. Rise and
  set come from sampling the altitude every 10 minutes across the local day and
  bisecting each horizon crossing, so a day with no moonrise (or a polar day or
  night) reads "Up all day"/"Down all day" instead of a wrong time.
- **Derived** (`Models/DerivedValues.swift`) — the NWS heat index (at or above
  80 °F) and wind chill (at or below 50 °F, wind at least 3 mph), each shown
  whenever it's defined, unlike the tile's single "Feels like" line. Also
  heating and cooling degree days, for the last 24 hours and month to date, on
  a 65 °F (18.3 °C) base, and FAO-56 Hargreaves reference evapotranspiration
  (ET₀, mm/day) from the 24-hour temperature range and the station's latitude.
- **Records** (`Models/RecordsStore.swift`) — the highest and lowest
  temperature, strongest gust and wettest day, each with its date. SenseCAP
  only keeps about 3 months of raw readings, so the app keeps its own summary
  of each complete local day (high, low, gust, rain) in Application Support,
  one JSON file per device. Rain is the sum of the non-negative steps in Rain
  Accumulation, so a station reset can't count as negative rainfall. Each
  refresh fetches up to 3 missing days, newest first, back to 90 days, with one
  all-measurements request per day. Days already stored are never fetched
  again, so the history fills in over the first few refreshes and then keeps
  growing. Today's running figures come from the 24-hour series the dashboard
  already downloads (`DailySummary.series`).
- **Wind Rose** (`Models/WindRose.swift`) — 16 compass sectors by five speed
  bands (0.5–2, 2–4, 4–6, 6–8 and ≥ 8 m/s, labelled in the user's units), from
  Wind Direction and Wind Speed readings paired when they're within 60
  seconds of each other. Readings below 0.5 m/s count as calm. The card also
  names the prevailing direction and the calm share. A segmented picker
  switches between 24 hours, 1 week and 1 month, and the pick is remembered
  (`@AppStorage("windRoseRange")`). 24 hours comes from the same daily fetch
  as the tiles. The longer ranges are fetched on demand by
  `SenseCAPClient.fetchWindRose(range:)` (two history requests, Wind
  Direction and Wind Speed) and reused for 10 minutes. A month asks SenseCAP
  for up to 12,000 readings per measurement (`WindRose.limit(for:)`), not the
  charts' 6,000, because a month of 5-minute readings is about 8,700.
- **Radar** (`Networking/RainViewerClient.swift`, `Views/RadarCard.swift`) —
  RainViewer's past ~2 hours of radar frames, animated every 0.7 s over an
  `MKMapView` centred on the station, with Pause/Play and the required
  "Weather data by RainViewer" credit. Frames come from RainViewer's free,
  keyless public API (`weather-maps.json`), and the list is reloaded every 10
  minutes, since RainViewer drops frames older than about 2 hours. The radar
  is **not** an `MKTileOverlay`. Swapping one tile overlay per frame made
  MapKit refetch every frame's tiles each step, so the map flashed blank, and
  hiding the other frames through renderer alpha doesn't work either (MapKit
  bakes the alpha into tiles as it draws them). Instead, a single
  `RadarOverlay` is drawn by a custom `RadarRenderer` from `RadarTileStore`,
  an in-memory cache of decoded tiles. Every frame's on-screen tiles are
  prefetched, the player only moves to frames whose tiles are all in, and
  switching frames is just a redraw from memory. RainViewer's free tiles
  stop at zoom 7 (deeper requests return a placeholder image), so deeper map
  zooms draw upscaled crops of the zoom-7 tile (`RadarTiles.source`), and
  the radar stays visible when zoomed in.

  **Rate limit.** RainViewer allows 500 tile requests a minute per IP
  address. Every device on the same home network shares that allowance, and
  over it, RainViewer answers `429` with `Retry-After: 60`.
  - **Failed tiles wait.** A tile whose fetch fails waits
    `RadarTileStore.retryDelay` (30 s) before it's fetched again.
  - **A 429 pauses everything.** After a 429, every fetch pauses for the
    Retry-After time.
  - **Why the wait matters.** The renderer fetches missing tiles each time it
    draws, and redraws when a fetch ends. Retrying at once therefore made a
    loop, which kept the limit exceeded and the radar blank after a zoom
    while the map stayed on screen.
  - **Fewer requests while zooming.** A zoom no longer prefetches all 13
    frames at every zoom level a pinch passes through. The frame on screen
    loads as it's drawn, and the other frames are prefetched once the
    gesture ends.
  - **Waiting banner.** While the frame on screen is missing tiles (still
    loading, waiting to retry, or paused by a 429), a "Waiting for radar
    data from RainViewer…" banner shows across the top of the map. It shows
    only after a second of waiting, so normal loading doesn't flash it, and
    the map checks every second, asking again for any tile whose wait is
    over.

## Widgets

`Widgets/Shared/WeatherWidget.swift` is one WidgetKit widget, compiled into
three extensions, each against its own app's `Models/`, `Networking/` and
`Formatting/`:

| Extension | Target (`project.yml`) | Families |
| --- | --- | --- |
| iOS Home Screen / Lock Screen | `SenseCAP_Weather Widgets` | small, medium, circular, rectangular, inline |
| watchOS complications | `SenseCAP_Weather Watch Widgets` | circular, rectangular, inline, corner |
| macOS desktop / Notification Center | `SenseCAP_Weather Widgets` in `macos/project.yml` | small, medium |

The widget fetches the latest reading from SenseCAP itself, every 15 minutes
(WidgetKit rations reloads, so it can't follow SenseCAP's 5-minute cadence).
It shows temperature, humidity, wind, rain, pressure, UV and today's
sunrise/sunset. It needs the credentials, the display units and the station
position, which the app hands over as one JSON item, `WidgetConfig`
(`Models/WidgetConfig.swift`). The app saves that item after each refresh and
asks WidgetKit to reload only when it changes. Settings → Reset clears it, so
the widgets go back to "Open SenseCAP Weather to set up".

The handover goes through the **keychain**, not an App Group. This project's
wildcard ad-hoc profile (`439DFSB44F.*`) can't carry an App Group, but it does
grant keychain sharing. So each app and its extension list
`$(AppIdentifierPrefix)org.davemercer.sensecap-weather.shared` as their first
`keychain-access-groups` entry (in each target's `.entitlements`, generated
from `project.yml`). New keychain items land in that first group by default,
which is why `KeychainStore` needs no access-group parameter. Items saved
before the entitlement existed stay readable, because an app's own
application-identifier group is always searched. On the watch, the
companion's paired credentials take the same route to its complications.

## Translations

The app, its widgets, the watch app and its complications are translated
into French, German, Spanish, Italian, Dutch, and Brazilian and European
Portuguese, picked automatically from the device language (Settings →
General → Language & Region, or the app's own entry in Settings) with
English as the fallback. There's no in-app language picker.

- `ios/Localization/Localizable.xcstrings` is one String Catalog shared by
  all four targets (`project.yml` adds the `Localization` folder to each
  one's sources); `InfoPlist.xcstrings` beside it translates the app name
  and the Bluetooth/location permission prompts. Keys are the English
  text, so an untranslated string shows in English.
- SwiftUI literals (`Text("Sunrise")`, `Button("Done")`, a
  `LocalizedStringKey` parameter such as `StationCard`'s `title`) are
  looked up automatically. Strings built in models or networking code use
  `String(localized:)`. The Records card's "Over N days since …" footer
  is a plural entry (`%#@days@`).
- `project.yml` sets `SWIFT_EMIT_LOC_STRINGS` and
  `LOCALIZATION_PREFERS_STRING_CATALOGS`, which XcodeGen doesn't enable
  on its own; without them Xcode can't find the Swift strings to export.
  After adding a string, build once in Xcode (it adds the new key to the
  catalog) and fill in its translations in the catalog editor, or export
  with `xcodebuild -exportLocalizations -project ios/SenseCAP_Weather.xcodeproj -localizationPath <dir>`.
- Compass points stay English internally (the forecast parsing and wind
  rose compare against them) and are translated for display by
  `MeasurementInfo.localizedCompassPoint(_:)`: W becomes O in French,
  Spanish and Italian; E becomes O in German; S and E become Z and O in
  Dutch; and E becomes L in Brazilian Portuguese.
- Pairing a SenseCAP Indicator also sends it the app's language (see
  [indicator/README.md](../indicator/README.md)'s "Translations").
- Not translated: National Weather Service forecast and alert text (the
  NWS publishes English only). Numbers keep a decimal point in every
  language. The unit tests assert English text, which is what the
  Simulator runs in by default.

## Unit tests

`SenseCAP_WeatherTests/` (XCTest, no third-party test packages) mirrors
`SenseCAP_Weather/`'s layout and covers `Formatting/`, `Models/`, and
`Networking/` — `Views/` is intentionally not unit tested (no first-party way
to unit test a SwiftUI view body without a snapshot/inspection library, which
would violate the no-third-party-dependency rule). `SenseCAPClient`,
`NWSClient`, `OpenMeteoForecastClient`, `AirQualityClient`, and
`ForecastService` each take an injectable `urlSession:` parameter (defaulting
to `.shared` for every real caller) so tests can exercise their actual
request-building/response-parsing code offline, via the stub
`Support/MockURLProtocol.swift`. `WatchConnectivityManagerTests` is limited
to a smoke test — see its doc comment for why there's nothing more
meaningful to assert without a real device pairing. `AstronomyTests` checks
against US Naval Observatory sunrise/sunset times and published 2024 moon
phases, `DerivedValuesTests` against the NWS charts and FAO-56's worked
examples, and `RecordsStoreTests` uses a temporary directory and a stub
SenseCAP session. `WidgetConfigTests` exercises the real keychain.

Run the suite:
```
xcodebuild -project ios/SenseCAP_Weather.xcodeproj -scheme SenseCAP_Weather -destination 'platform=iOS Simulator,name=iPhone 12,OS=26.5' test
```
Don't pass `CODE_SIGNING_ALLOWED=NO` here (unlike the plain compile-check
command above) — an unsigned test bundle can't read/write the Simulator's
Keychain, which `KeychainStoreTests`/`CredentialsStoreTests` need; automatic
Simulator signing needs no paid developer account.
