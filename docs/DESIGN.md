# SenseCAP Weather — Multi-Platform Design & Maintenance Reference

**Rev. 2026-12-11**

One weather-station data set, nine independent clients and a set of server-side
daemons. This document explains how each one is built, what they share, what they
deliberately don't, and what a maintainer needs to keep any of them running.

| | |
|---|---|
| **Status** | All targets feature-complete |
| **Data source** | SenseCAP Portal HTTP API |
| **Third-party deps** | None on most platforms; two documented exceptions on iOS; the Android app uses open-source libraries by design (§09) |
| **Repo** | `SenseCAPWeather` |

This file is a companion to — not a replacement for — the per-platform `README.md`
files, each of which carries the full detail for its target. See also
[`CLAUDE.md`](../CLAUDE.md) for the build/run/test command set.

---

## Contents

- [00 · Overview](#00--overview)
- [01 · System architecture](#01--system-architecture)
- [02 · Shared domain model](#02--shared-domain-model)
- [03 · External APIs](#03--external-apis)
- [04 · Apache web implementation](#04--apache-web-implementation)
- [05 · iOS app](#05--ios-app)
- [06 · watchOS companion](#06--watchos-companion)
- [07 · macOS app](#07--macos-app)
- [08 · Windows app](#08--windows-app)
- [09 · Android app](#09--android-app)
- [10 · SenseCAP Indicator firmware](#10--sensecap-indicator-firmware)
- [11 · Server daemons](#11--server-daemons)
- [12 · Build / test reference](#12--build--test-reference)
- [13 · Maintenance playbook](#13--maintenance-playbook)

---

## 00 · Overview

### What this project is

SenseCAP Weather pulls telemetry from a [SenseCAP Portal](https://sensecap.seeed.cc/portal/)
weather station via the [SenseCAP Device Data API](https://sensecap-docs.seeed.cc/device_data.html)
and presents it. Every measurement the station reports is shown; the raw JSON
endpoints are exact passthroughs of SenseCAP's own responses. Where a client
renders a human-readable dashboard it also adds a **forecast** (US National Weather
Service, with an Open-Meteo global fallback in the native apps) and an **Air
Quality** tile (Open-Meteo) — both located using the station's *own registered
position on SenseCAP*, never a separate configured coordinate.

### The governing rules

1. Raw data comes from the SenseCAP HTTP APIs. The only exceptions are forecast and
   air-quality display (NWS / Open-Meteo) — and even then the *location* comes from
   SenseCAP.
2. Data is available in JSON form.
3. Every endpoint documented at `device_data.html` is implemented.
4. Application ID and API key are read from config / secure storage — **never
   hardcoded**.
5. No third-party packages, with two documented exceptions on iOS (Espressif's
   `ESPProvision` BLE SDK and its transitive `SwiftProtobuf`) and one platform-wide
   exception: the **Android** app deliberately uses open-source libraries (OkHttp,
   osmdroid, Espressif's `esp-idf-provisioning-android` and their dependencies),
   because Android has no built-in map view, BLE provisioning client or modern HTTP
   client. Each is listed with its licence in `android/README.md` and in the app.

### How the pieces relate

There is **no shared server and no shared runtime** between any of the nine
clients. Each is an independent client of SenseCAP (and NWS / Open-Meteo). Two of
them are companions rather than independent targets: the **watchOS** app (an
embedded target inside the iOS Xcode project, credentialed over WatchConnectivity)
and the **SenseCAP Indicator** firmware (a separate ESP32-S3 device, credentialed
over BLE pairing initiated by the iOS or Android app). The server **daemons** are a separate
concern again: a producer/consumer pipeline on one host, connected only by a
shared file.

The implementations were built in sequence, and later ones were *ported* from
earlier ones rather than designed fresh — but porting lineage implies no runtime
dependency. Section 01 shows both the runtime picture and the derivation lineage.

---

## 01 · System architecture

Two views carry this section: the runtime topology (who talks to whom) and the
code-derivation lineage (which implementation was ported from which). They
deliberately disagree — the Windows app is a near-verbatim port of the macOS app,
yet at runtime the two share nothing at all.

### Figure 1 — Runtime topology

```mermaid
flowchart LR
    subgraph clients["Clients — independent, no shared process"]
        AP[Apache CGI]
        IOS[iOS app]
        WOS[watchOS - paired]
        MAC[macOS app]
        WIN[Windows app]
        AND[Android app]
        IND[Indicator firmware]
    end
    IOS -. WatchConnectivity .-> WOS

    SC[("SenseCAP HTTP API<br/>sensecap.seeed.cc/openapi")]
    NWS[National Weather Service<br/>api.weather.gov — US only]
    OM[Open-Meteo<br/>air quality + forecast fallback]

    AP & IOS & MAC & WIN & AND & IND -->|HTTPS + Basic auth<br/>App ID : API key| SC
    AP & IOS & MAC & WIN & AND & IND -->|dashboard clients only| NWS
    AP & IOS & MAC & WIN & AND & IND -->|dashboard clients only| OM

    subgraph daemons["Server daemons — separate host, producer/consumer via one file"]
        POLL[Poller]
        FILE[("/var/tmp/SenseCAP.data<br/>JSON envelope")]
        WUP[WU Publisher]
        CWP[CWOP Publisher]
    end
    POLL -->|polls &ge; every 360s| SC
    POLL -->|atomic write on new reading| FILE
    FILE -->|read &ge; every 10s| WUP
    FILE -->|read &ge; every 10s| CWP
    WUP -->|PWS Upload Protocol / HTTPS| WU[Weather Underground]
    CWP -->|APRS-IS raw TCP :14580| CWOP[CWOP]
```

Every client authenticates to SenseCAP itself with the station's App ID / API key
over HTTP Basic. Dashboard clients (Apache, iOS, macOS, Windows, Android, Indicator)
additionally call NWS and Open-Meteo directly. The daemons run on their own host
and never touch a client; the poller is the only daemon that calls SenseCAP.

### Figure 2 — Code derivation lineage

```mermaid
flowchart LR
    AP[Apache CGI<br/>Python 3, reference logic] -->|re-expressed across languages| IOS[iOS app<br/>SwiftUI, canonical app]
    IOS -->|port: 3 one-line diffs| MAC[macOS app]
    MAC -->|port: type-for-type C#| WIN[Windows app / WPF]
    IOS -->|port: file-for-file Kotlin| AND[Android app<br/>Compose]
    IOS -. reduced-scope companion .-> WOS[watchOS<br/>one screen, no charts]
    IOS -. reduced-scope companion .-> IND[Indicator firmware<br/>ESP-IDF / C / LVGL]
```

Solid arrows are near-verbatim ports (**macOS** differs from iOS by three one-line
comments/strings; **Windows** is a type-for-type C# translation of macOS;
**Android** is a file-for-file Kotlin translation of iOS). Dashed
arrows are deliberately trimmed companions. Only the Apache → iOS step is a genuine
re-design across languages. **None of these arrows is a runtime call.**

### Why "duplicate rather than share"

Every client re-implements the same domain logic — measurement labels, unit
conversions, the Air Quality location rule, the rolling-24h rain total, the NWS
period-pairing — rather than calling a shared library or backend. This is
intentional: it keeps each target buildable and shippable on its own toolchain
with no cross-repo coupling, and it is the reason most platforms need no third-party dependencies (Android's
libraries replace missing *platform* pieces, never shared logic). The cost is real:
**a change to shared behaviour must be applied in up to nine places.** Section 13
lists those places
for the common change types.

---

## 02 · Shared domain model

These concepts appear, in near-identical form, in every client. The canonical
Python lives in `apache/cgi-bin/_measurements.py` and `_weather_readings.py`; the
Swift mirror is `Models/Measurement.swift` / `Formatting/`; the C mirror is
`indicator/main/format/`; the C# mirror is
`windows/SenseCAP_Weather/Models` and `Formatting`; the Kotlin mirror is
`android/app/src/main/java/org/davemercer/sensecapweather/models/` and `formatting/`.

### Measurement IDs

SenseCAP identifies each sensor channel by a numeric `measurement_id` (a string in
JSON). Clients keep a table of the weather-relevant IDs → (label, unit, icon).
Anything not in the table still renders, with a generic "Measurement `<id>`" label
and no unit. Tiles are shown in a fixed priority order; unlisted IDs sort last, by
ID.

| id | Label | SenseCAP unit | Notes |
|---|---|---|---|
| `4097` | Temperature | °C | priority 1; also feeds the Indicator idle screen & the WU/CWOP dew-point calc |
| `4098` | Humidity | % | priority 2 |
| `4101` | Barometric Pressure | Pa | priority 3 |
| `4105` | Wind Speed | m/s | priority 4 |
| `4104` | Wind Direction | ° | priority 5; rendered as a 16-point compass + rotating needle |
| `4191` | Peak Wind Gust | m/s | priority 6 |
| `4113` | Rainfall (hourly) | mm/hour | priority 7 |
| `4213` | **Rain (Last 24h)** | mm | priority 8; **not** shown raw — see "Rolling 24-hour rain" |
| `4099` | Light Intensity | Lux | priority 9; omitted by the WU/CWOP publishers (no reliable W/m² conversion) |
| `4190` | UV Index | — | priority 10; rendered with a Low/Moderate/High/Very High/Extreme badge |
| `4100` | CO2 | ppm | priority 11; distinct from the Indicator's onboard "Indoor CO2" |
| `4202` | Dew Point Temperature | °C | priority 12 |
| `4102` / `4103` / `4124` / `4203` | Soil temp / Soil moisture / Water temp / Temperature | °C, % | recognised but unprioritised |

### Unit preferences

Clients with a dashboard let the user pick display units in three categories,
defaulting to **Fahrenheit / inHg / knots** on a fresh install (the Apache page's
fallback matches). SenseCAP's raw value is stored; conversion happens *at render
time*, so changing a unit updates every tile and chart axis instantly with no
re-fetch.

| Category | Options |
|---|---|
| Temperature | Celsius, Fahrenheit |
| Pressure | inHg, mmHg, hPa |
| Wind Speed | m/s, knots, mph, km/h, `smoots-per-fortnight` |

Storage: Apache — browser cookies (`unit_temperature` etc., 1-year). Apple —
`@AppStorage` (UserDefaults). Windows — `settings.json`. Indicator — NVS. watchOS —
pushed from iOS over WatchConnectivity (no picker of its own).

The same Temperature/Wind preferences also apply to forecast cards; Pressure does
not (not part of a forecast).

### Rolling 24-hour rain

SenseCAP's Rain Accumulation (`4213`) is a running total *since the station was
last physically reset* — it can climb for months. Every human-readable surface
replaces it with a **computed rolling 24-hour total**: fetch `4213`'s
trailing-24h history and sum only the non-negative increase between consecutive
readings. A mid-window counter reset (raw value drops) counts the whole post-reset
reading as new rain, so the total is never negative. If the extra history fetch
fails, the tile is omitted that cycle — it never falls back to the misleading raw
value. The raw JSON passthrough endpoints (`view_latest_telemetry_data`,
`list_telemetry_data`) are unaffected.

- Apache: `_weather_readings.rolling_rain_total_mm()`
- Swift: `RainAccumulation.rollingTotal(from:)`
- C#: `RainAccumulation.RollingTotal()`
- C: derived in `net/sensecap_client.c`

The daemons need windowed rain too but on *different* windows, so they carry their
own stateful trackers (persisted to `/var/tmp`): the WU publisher derives
`dailyrainin` (since local midnight); the CWOP publisher derives both `P` (since
local midnight) and `p` (trailing 24h, sliding).

### Station position & name

The forecast and Air Quality tile need coordinates. These come from the station's
registered position on SenseCAP via the Device Management API's `view_devices` (a
POST with a JSON body — unlike the GET Device Data endpoints), **not** a separate
config setting. There is exactly one source of truth; if it says "no position",
the fix is to set the device location in the SenseCAP Portal. The same call
returns the device display name, used for the dashboard subtitle. The CWOP
publisher is the one exception — it isn't a SenseCAP API client, so it takes
`latitude` / `longitude` from its own config.

### Forecast

NWS (`api.weather.gov`, free, no key, **US only**) provides an hourly and a 7-day
forecast, with day/night periods paired into daily highs/lows and each period's
`shortForecast` text keyword-mapped to an icon. NWS reports °F and wind as free
text ("5 to 10 mph"); clients normalise to canonical °C / m/s then re-convert to
the user's chosen unit at render time, regex-parsing the wind text.

- **Apache**: NWS only. Out-of-coverage or unreachable → "Forecast unavailable".
- **iOS / macOS / Windows**: `ForecastService` tries NWS, then falls back to
  `OpenMeteoForecastClient` (global, WMO weather-code vocabulary) for any
  non-cancellation failure — essential for the Local Forecast tab, which uses the
  device's own GPS location.
- **watchOS / Indicator**: no forecast screen.

Each forecast card also shows an AQI figure from Open-Meteo where its shorter
(~4–5 day) horizon reaches; the last day or two legitimately has none.

### Air Quality

Open-Meteo Air Quality API (free, no key, global), located by the SenseCAP station
position. Shows US AQI, a six-tier risk badge (Good → Hazardous), and current
PM2.5. Clickable for the same history chart as the sensor tiles. Degrades by
disappearing silently — never an error — if there's no position or the API is
unreachable.

### Severity tiers

A shared four-level scale (`good` / `warning` / `serious` / `critical`) colours the
UV Index and Air Quality badges. UV: `<3` Low, `<6` Moderate, `<8` High, `<11`
Very High, else Extreme.

### Credential model

| Client | Device EUI (not secret) | App ID + API key (secret) |
|---|---|---|
| Apache | `apache/config/config.ini` `[sensecap]` — gitignored, never committed | (same file) |
| iOS / macOS / watchOS | UserDefaults | Keychain (`KeychainStore.swift`, Security.framework) |
| Windows | `%LOCALAPPDATA%\SenseCAP_Weather\settings.json` | Windows Credential Manager (`CredentialManagerStore.cs`, P/Invoke) |
| Android | `shared_prefs/credentials.xml` (app-private) | Same file, AES-GCM encrypted under an Android Keystore key (`models/CredentialsStore.kt`) |
| Indicator | NVS (`storage/credentials_store.c`) | NVS; Wi-Fi creds in the driver's own NVS store |
| Daemons | `/etc/sensecap-weather/*.ini`, owned by the unprivileged `sensecap` account | (same file) |

Native apps **verify credentials with a live request during onboarding** before
saving. watchOS and Indicator have no onboarding UI — they receive credentials
from the iOS app (WatchConnectivity / BLE respectively; the Android app can also
pair an Indicator).

---

## 03 · External APIs

### SenseCAP

Base URL `https://sensecap.seeed.cc/openapi` (China portal:
`sensecap.seeed.cn/openapi`). Auth is HTTP Basic with `App ID : API key`. Device
Data endpoints are GET + query string; Device Management's `view_devices` is POST +
JSON body. Application-level errors come back as HTTP 200 with a non-`"0"` `code`
field and a `msg` — clients must check `code`, not just the HTTP status.

| Endpoint | Shape | Used by |
|---|---|---|
| `view_latest_telemetry_data` | latest reading per channel; regular, `Codable`-friendly | every client; cached 5 min |
| `list_telemetry_data` | history; heterogeneous `data.list = [[meta…],[series…]]` tuple-of-arrays — walked as dynamic JSON, not decoded | history charts, rolling-rain calc |
| `aggregate_chart_points` | averaged buckets by `interval` minutes | Apache raw endpoint only |
| `view_devices` | POST; position + `device_name` | dashboard clients (location + subtitle) |

### National Weather Service

`api.weather.gov`. No key, but requires a descriptive `User-Agent` (each app sets
its own — `…-iOS/1.0`, `…-macOS/1.0`, etc.; this is one of the three deliberate
iOS↔macOS source diffs). Two-step: `/points/{lat},{lon}` → grid URLs →
`/gridpoints/…/forecast` and `…/forecast/hourly`. US locations only.

### Open-Meteo

`air-quality-api.open-meteo.com` and `api.open-meteo.com`. No key, global.
"Current" AQI is bucketed to the hour (drives the Apache 60-minute cache).
`timezone=auto` is used sparingly — the Indicator does a separate minimal call for
the UTC offset rather than letting it shift the timestamps in the data calls.

---

## 04 · Apache web implementation

| | |
|---|---|
| **Location** | `apache/` |
| **Language** | Python 3 standard library only — no venv, no pip |
| **Runtime** | Apache `mod_cgi` / `mod_cgid`; one process per request, no daemon |
| **Hosts** | macOS `httpd`, Raspberry Pi / Ubuntu `apache2` |
| **Deploy** | `scripts/install_pi.sh` → `/opt/weatherstation` (re-run after `git pull`); `uninstall_pi.sh` reverses it |

### Module layout (`cgi-bin/`)

| file | Responsibility |
|---|---|
| `_common.py` | config load, Basic auth, `fetch_sensecap()` / `fetch_sensecap_cached()`, CGI response writers, `ApiError`, `run()` dispatcher |
| `_cache.py` | on-disk cache under `apache/cache/`, keyed on endpoint+query, TTL judged against the *reading's own* timestamp |
| `_measurements.py` | labels, priority order, icon keys, compass, UV risk tier |
| `_weather_readings.py` | fetch + format readings, unit conversion, history fetch, rolling-rain, the smoots joke |
| `_weather_icons.py` | inline hand-drawn SVG icon set |
| `_unit_preferences.py` | reads/validates the three unit cookies from `HTTP_COOKIE` |
| `_device_position.py` | `view_devices` → position + name; 24h cache keyed on fetch time |
| `_forecast.py` | NWS client, period pairing, wind-text conversion, condition→icon keywords |
| `_air_quality.py` | Open-Meteo current / forecast / history, `_AQI_TIERS` |

### Endpoints

All take `device_eui` (query param, or `config.ini` fallback) and return upstream
JSON, or `{"error": "…"}` with a non-2xx status.

| path | Output | Cached |
|---|---|---|
| `view_latest_telemetry_data.py` | raw JSON passthrough | 5 min (reading timestamp) |
| `list_telemetry_data.py` | raw JSON; `limit`, `time_start`, `time_end` | no |
| `aggregate_chart_points.py` | raw JSON; `interval` | no |
| `current_weather.py` | graphical HTML dashboard: stat tiles, compass needle, UV badge, click-for-chart modal, NWS 24h+7d forecast, unit picker (cookie) | reuses the 5-min latest cache |
| `current_weather_txt.py` | plain HTML table; reads the same unit cookies | as above |
| `weather_history.py` | `{label, unit, points:[[epoch_ms, value]…]}` in display units; `measurement_id` + `range` (`24h`/`7d`/`30d`) | no |
| `air_quality_history.py` | same shape, from Open-Meteo hourly history | no |

### Figure 3 — Apache caching

```mermaid
flowchart LR
    REQ[HTTP request] --> LAT{latest / current_weather / txt}
    REQ --> HIST[list / aggregate / *_history]
    LAT --> CACHE[("apache/cache/<br/>fresh if age &lt; 5 min<br/>key = reading timestamp")]
    CACHE -->|hit| SERVE[serve — no upstream call]
    CACHE -->|miss / stale| SC[SenseCAP view_latest_telemetry_data]
    SC -->|write back| CACHE
    HIST -->|always live| SC2[SenseCAP history / Open-Meteo]
```

Only the latest-telemetry family is cached, and staleness is measured from the
reading's own timestamp (SenseCAP refreshes on a ~5-minute cadence, so an earlier
re-fetch returns the same bytes). The device position is cached 24h (keyed on
fetch time — static data); the Open-Meteo current AQI 60 min. Time-ranged queries
are never cached.

### Testing

```
python3 -m py_compile apache/cgi-bin/*.py
QUERY_STRING="device_eui=2CF7F1C0XXXXXXXX" python3 apache/cgi-bin/view_latest_telemetry_data.py
python3 -m unittest discover -s apache/tests -v
```

The suite (`apache/tests/`) stubs `urllib.request.urlopen`, points the cache at a
`TemporaryDirectory`, and drives each endpoint end-to-end through a fake
`QUERY_STRING` with stdout captured.

---

## 05 · iOS app

| | |
|---|---|
| **Location** | `ios/` (also contains the watchOS target) |
| **Min OS** | iOS 26.0 |
| **Frameworks** | SwiftUI, Charts, Security, CoreLocation, WatchConnectivity — plus `ESPProvision` + `SwiftProtobuf` (the one exception, BLE pairing only) |
| **Project** | XcodeGen — `project.yml` is source of truth; `xcodegen generate` builds *both* the iOS and watch targets |

### Layered structure

The canonical layering that macOS, Windows and (in reduced form) watchOS and the
Indicator all mirror:

| Layer | Key types | Role |
|---|---|---|
| `Models/` | `Credentials`/`CredentialsStore`, `KeychainStore`, `Measurement`, `Reading`, `Severity`, `AirQuality`, `DevicePosition`, `Forecast`, `RainAccumulation`, `LocationProvider`, `AppTheme` | value types + persistence; no UI |
| `Networking/` | `SenseCAPClient` (actor), `AirQualityClient`, `NWSClient`, `OpenMeteoForecastClient`, `ForecastService`, `IndicatorProvisioningClient`, `SenseCAPModels` | one actor per remote service; each takes an injectable `urlSession` for tests |
| `Formatting/` | `UnitConversion`, `UnitPreferences`, `ReadingFormatter` | raw value → display string / chart value, parameterised by `UnitPreferences` |
| `Connectivity/` | `WatchConnectivityManager` | pushes credentials + unit prefs to the watch on change (iOS-only file) |
| `Views/` | `OnboardingView`, `HomeView` (3-page pager), `DashboardView`, `ForecastView`, `LocalForecastView`, `HistoryChartView`, `SettingsView`, `AddIndicatorView`, tiles/badges/cards | SwiftUI; each page owns its own `NavigationStack` and async work (`.task`/`.refreshable`) |

### Screens

- **Dashboard** — adaptive-column tile grid, pull-to-refresh + 5-minute
  auto-refresh; tap a tile (incl. Air Quality) for a Swift Charts history chart
  with Catmull-Rom smoothing, a range picker (24h/7d/30d) and a `chartXSelection`
  crosshair.
- **Forecast** (swipe left) — 7-day grid from the station position; tap a day for
  its 24-hour breakdown in a sheet.
- **Local Forecast** (swipe left again) — same layout, sourced from the phone's own
  CoreLocation fix; the only place the app asks for location permission.
- **Settings** (⋯) — Appearance (Light/Dark/System via `@AppStorage("appTheme")` +
  a `.id(theme)` hierarchy rebuild to defeat a `UIPageViewController`
  trait-collection bug), Units, "Add SenseCAP Indicator", "Change Device /
  Credentials".

### SenseCAPClient contract

`fetchLatestReadings()` decodes the regular response, checks `code == "0"`, builds
sorted `Reading`s, then — if a `4213` reading is present — makes one extra
`fetchHistory(…, range: .day)` call and swaps in the rolling total (omitting the
reading on failure, rethrowing `CancellationError`). `fetchDeviceInfo()` POSTs
`view_devices`; its parsing is extracted to a pure
`parseDeviceInfo(from:deviceEUI:)` for testability.

### Build & test

```
# compile-check — use -scheme + -destination, never a bare -sdk
xcodebuild -project ios/SenseCAP_Weather.xcodeproj -scheme SenseCAP_Weather \
  -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build

# tests — omit CODE_SIGNING_ALLOWED (Keychain tests need a signed bundle)
xcodebuild -project ios/SenseCAP_Weather.xcodeproj -scheme SenseCAP_Weather \
  -destination 'platform=iOS Simulator,name=iPhone 17' test
```

> **Gotcha** — A `-target` build (rather than `-scheme`) fails compiling
> `ESPProvision` with *"unable to resolve module dependency: SwiftProtobuf"*. A
> bare `-sdk` override fails with *"Multiple commands produce … SenseCAP_Weather.app"*
> because of the embedded watch target. Always `-scheme` + `-destination`.

---

## 06 · watchOS companion

| | |
|---|---|
| **Location** | `ios/SenseCAP_Weather Watch App/` — no project of its own |
| **Min OS** | watchOS 10.0 (deliberately low — this runs on watches people already own) |
| **Build** | embedded target in `ios/SenseCAP_Weather.xcodeproj`; installing the iOS app installs it |
| **Frameworks** | SwiftUI, WatchConnectivity, Security, Foundation |

### Pairing — the one real architectural difference

No onboarding UI (re-typing an API key on a watch keyboard is untenable). The
onboarded iOS app pushes credentials *and* unit preferences in a single
`updateApplicationContext` dictionary whenever they change, on launch, and on
`sessionWatchStateDidChange`. `updateApplicationContext` is chosen over
`sendMessage`/`transferUserInfo` because it only needs to deliver the *latest*
values and doesn't require reachability. Runtime pairing is established by the
watch target's `WKCompanionAppBundleIdentifier` key, not the build-time embedding.
`WKRunsIndependentlyOfCompanionApp` lets it keep working on cached credentials with
the phone absent.

Until credentials arrive at least once it shows `PairingPlaceholderView`. The
context handler only applies non-empty contexts, so an unrecognised field can't
corrupt a good store — and there is currently **no way to clear credentials from
the watch itself**.

### Deliberately absent

- History charts — `HistoryPoint`/`HistoryRange`/`AQIForecast` trimmed;
  `fetchHistory()`/`fetchForecast()` not exposed (one narrow internal
  `list_telemetry_data` call remains, only to compute the rolling-24h rain number).
- NWS forecast screen — no `NWSClient` here.
- Appearance picker — always follows System.

Everything else (tile content, unit conversion, UV/AQI badges, SenseCAP-position
AQI sourcing, rolling rain) is unchanged from iOS.

### Test

```
xcodebuild -project ios/SenseCAP_Weather.xcodeproj -scheme "SenseCAP_Weather Watch App" \
  -destination 'platform=watchOS Simulator,name=Apple Watch Series 9 (45mm),OS=10.5' test
```

> **Note** — The watchOS Simulator's URL loader doesn't route POST-with-body
> through a custom `URLProtocol`, so `fetchDeviceInfo()` is tested via the pure
> `parseDeviceInfo` rather than end-to-end. The app icon must be a real 1024×1024
> flat PNG with `idiom: "universal", platform: "watchos"` — an empty slot or
> `idiom: "watch"` passes `xcodebuild` but fails the Watch-app-triggered install.

---

## 07 · macOS app

| | |
|---|---|
| **Location** | `macos/` |
| **Min OS** | macOS 26.0 |
| **Relationship** | file-by-file copy of `ios/SenseCAP_Weather/` |
| **Bundle ID** | `org.davemercer.sensecapweather` — same as iOS (Apple's "same app on another platform"); still independently signed, separate Keychain |

`Models/`, `Networking/`, `Formatting/` are **identical to iOS bar three one-line
differences**: the `NWSClient` `User-Agent` string, and a platform word in two doc
comments (`Credentials.swift`, `Measurement.swift`). The real divergences, all
forced by missing macOS APIs:

- `HomeView`: plain `TabView` (native tab strip) instead of `TabView(.page)` — no
  swipe gesture on a Mac. Same three tabs.
- `LocationProvider`: byte-identical file, but a `#if os(macOS)` branch — no
  `.authorizedWhenInUse`, a grant lands on `.authorizedAlways`.
- `OnboardingView`: no `.textInputAutocapitalization`; uses `.formStyle(.grouped)`.
- Toolbar placements: `.primaryAction`/`.confirmationAction` instead of
  `.topBarTrailing`; sheets get an explicit `.frame` instead of
  `.presentationDetents`.

No `Connectivity/` (no watch). Window has `minWidth: 640, minHeight: 560`,
otherwise freely resizable — the tile grid just adds columns.

```
xcodebuild -project macos/SenseCAP_Weather.xcodeproj -target SenseCAP_Weather -sdk macosx CODE_SIGNING_ALLOWED=NO build
xcodebuild -project macos/SenseCAP_Weather.xcodeproj -scheme SenseCAP_Weather -sdk macosx test
```

---

## 08 · Windows app

| | |
|---|---|
| **Location** | `windows/` |
| **Stack** | WPF, .NET 8, target `net8.0-windows10.0.19041.0` (the WinRT geolocation projection needs the versioned TFM) |
| **Relationship** | type-for-type C# translation of `macos/SenseCAP_Weather/`; same module boundaries, conversion math, ID tables, request/response shapes |
| **Project** | plain `.csproj` — no generation step |

### Platform substitutions

| Apple concept | Windows equivalent | File |
|---|---|---|
| SF Symbols | Unicode emoji (Segoe UI Emoji) | `Models/MeasurementInfo.cs` |
| Keychain | Credential Manager (advapi32 P/Invoke) | `Models/CredentialManagerStore.cs` |
| UserDefaults / `@AppStorage` | `settings.json` + `INotifyPropertyChanged` | `Models/AppSettings.cs` |
| Core Location | `Windows.Devices.Geolocation.Geolocator` | `Models/LocationProvider.cs` |
| Swift Charts | hand-drawn `Canvas` (straight segments, area fill, crosshair) | `Views/HistoryChartWindow.xaml.cs` |
| `.preferredColorScheme` | `ThemeManager` — palette in code, swaps `Application.Resources` brushes; each Window sets its own `Background` | `Support/ThemeManager.cs` |
| SwiftUI `View` | `UserControl` (in-window) / `Window` + `ShowDialog()` (sheets); fetch logic in code-behind, no ViewModel layer | `Views/*.xaml.cs` |
| `TabView(.page)` | restyled `TabControl` | `Views/HomeView.xaml` |

> **Theme gotcha** — WPF auto-freezes brushes loaded from a compiled XAML resource
> dictionary once consumed through a Style Setter — mutating one in place silently
> no-ops. `ThemeManager` holds the palette in code and each `Window` sets
> `Background` / `TextElement.Foreground` as attributes on the `<Window>` tag, not
> via an implicit `TargetType="Window"` style (which never repainted).

```
dotnet build windows/SenseCAP_Weather/SenseCAP_Weather.csproj
dotnet test windows/SenseCAP_WeatherTests/SenseCAP_WeatherTests.csproj   # MSTest; real Credential Manager, scoped aside via SENSECAP_WEATHER_STORAGE_SCOPE=tests
```

---

## 09 · Android app

| | |
|---|---|
| **Location** | `android/` |
| **Stack** | Kotlin, Jetpack Compose, Material 3; minSdk 29, target/compile 37; AGP + Gradle Kotlin DSL (`gradle/libs.versions.toml`) |
| **Relationship** | file-for-file Kotlin translation of `ios/SenseCAP_Weather/` (`models/`, `networking/`, `formatting/`, `ui/`, `widget/`, `indicator/`) |
| **Project** | Gradle is the source of truth — no generation step |
| **Output** | an APK (not an App Bundle), release-signed from the gitignored `android/keystore.properties` |
| **Third-party** | OkHttp, osmdroid, `esp-idf-provisioning-android` (+ protobuf-javalite, Tink, Gson, EventBus), kotlinx, AndroidX — table in `android/README.md` |

### Platform substitutions

| Apple concept | Android equivalent | File |
|---|---|---|
| SF Symbols | Material Symbols | `ui/Icons.kt` |
| Keychain | Android Keystore AES-GCM key + app-private SharedPreferences | `models/CredentialsStore.kt` |
| UserDefaults / `@AppStorage` | SharedPreferences, same key names, exposed as `StateFlow` | `models/Settings.kt` |
| Core Location | `LocationManagerCompat.getCurrentLocation` (coarse only; no Play services) | `ui/LocationProvider.kt` |
| Swift Charts | hand-drawn Compose `Canvas` (Catmull-Rom, pinch/pan, visible-window callback) | `ui/LineChart.kt`, `ui/ChartViewport.kt` |
| MapKit + `RadarOverlay` | osmdroid (OSM tiles) + custom `Overlay` over a RainViewer tile store | `ui/RadarCard.kt`, `ui/RadarTiles.kt` |
| WidgetKit | Jetpack Glance widget + WorkManager 15-minute refresh (same process: no credential hand-over) | `widget/` |
| ESPProvision | `esp-idf-provisioning-android` (same Security 1 / `sensecap-creds` protocol) | `indicator/IndicatorProvisioningClient.kt` |
| `TabView(.page)` | `HorizontalPager`; sheets → `ModalBottomSheet` | `ui/HomeScreen.kt` |
| String Catalogs | `res/values-*/strings.xml`, names derived from the English text | `res/` |

> **Release-build gotcha** — release APKs are shrunk by R8. Anything reached by
> reflection (kotlinx.serialization, EventBus `@Subscribe`, the ESP SDK's protobuf
> messages, Tink) needs a rule in `app/proguard-rules.pro`; always test the
> *release* APK after a dependency change. The ESP SDK's QR-scanner dependencies
> (ML Kit, Play services, Firebase data-transport, CameraX, ZXing) are excluded in
> `app/build.gradle.kts` to keep telemetry and closed-source code out — don't let
> them back in.

```
cd android && export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
./gradlew assembleRelease            # → app/build/outputs/apk/release/app-release.apk
./gradlew testDebugUnitTest          # JUnit 4 on the JVM (+ MockWebServer, TranslationsTest)
./gradlew connectedDebugAndroidTest  # emulator: the real Keystore credential store
```

---

## 10 · SenseCAP Indicator firmware

| | |
|---|---|
| **Location** | `indicator/` |
| **Hardware** | SenseCAP Indicator — ESP32-S3 (runs this app + drives the RGB-parallel LCD directly) + RP2040 (touch, onboard sensors); 3.95" 480×480 touchscreen; Wi-Fi + BLE; USB-C powered |
| **Toolchain** | ESP-IDF v5.3.5 + LVGL 8.3 (not v6.x — see README); `idf.py set-target esp32s3` |
| **External prereq** | Seeed's `SenseCAP_Indicator_ESP32` repo cloned as a sibling (board-support code, ~2.5 MB); referenced via `EXTRA_COMPONENT_DIRS`, not vendored. Override with `SENSECAP_INDICATOR_BSP_DIR`. |
| **Status** | flashed & verified on physical hardware — Wi-Fi, HTTPS fetches, LVGL dashboard, 24h chart, BLE pairing, onboard sensors all confirmed |

### Module map (`main/`)

| dir | Files & role | Mirrors |
|---|---|---|
| `/` | `app_main.c` — boot sequence, Wi-Fi event handler, refresh timer | `SenseCAP_WeatherApp.swift` + `DashboardView.task` |
| `board/` | `display_init` — `bsp_board_init()` + LVGL v8 port, direct-mode double buffer, `display_lvgl_lock/unlock`, theme apply | — |
| `net/` | `sensecap_client`, `air_quality_client`, `history_cache` (PSRAM, 5-min refresh), `provisioning` (BLE), `http_time` | `SenseCAPClient.swift` / `_common.py` |
| `sensor/` | `cobs` (COBS codec, ported verbatim from Seeed), `onboard_sensor` (RP2040 UART link, SCD41 CO2 + SHT41 temp/humidity + TVOC), `onboard_sensor_history` (local PSRAM 288-point rolling 24h) | no equivalent — Indicator-only |
| `storage/` | `credentials_store`, `unit_preferences_store`, `theme_store`, `screen_timeout_store` — all thin NVS wrappers | `KeychainStore.swift` / UserDefaults |
| `format/` | `measurement`, `unit_conversion`, `unit_preferences`, `local_time` | `Measurement.swift` / `_measurements.py` |
| `ui/` | `provisioning_choice_screen`, `manual_entry_screen` (5-step wizard), `dashboard_tileview` (3×3 `lv_tileview`), `tile`, `history_chart` (24h only), `settings_screen`, `idle_screen` | SwiftUI `Views/` |

### Figure 4 — Indicator boot & task model

```mermaid
flowchart TD
    A[NVS + stores + history_cache init] --> B[display_init - before Wi-Fi<br/>screen must light even if net hangs]
    B --> C[onboard_sensor_init - RP2040 UART]
    C --> D[wifi_init_common - stack always up]
    D --> E{provisioning_is_complete?<br/>Wi-Fi creds AND SenseCAP creds}
    E -->|no| F[provisioning chooser:<br/>BLE pair ESPProvision<br/>or manual 5-step wizard]
    F -->|creds stored| E
    E -->|yes| G[connect &rarr; NTP sync &rarr; fetch device info &rarr; start_dashboard]
    G --> H[dashboard + idle_screen watcher<br/>5-min timer &rarr; refresh_task on own 8KB stack:<br/>readings + AQ + history_cache_refresh<br/>+ onboard_sensor_history_sample]
```

Ordering is load-bearing: **display before Wi-Fi** (a blank screen with a crashing
Wi-Fi bring-up behind it was a real bug); the network stack comes up
unconditionally (calls against an un-started TCP/IP stack *assert*, they don't
fail soft); HTTPS fetches run on dedicated 8 KB-stack tasks (a TLS handshake
overflows the 3.5 KB main task); `idle_screen_init()` must run *after* the
dashboard is the active screen.

### Notable design points

- **History is 24h only.** The 7d/30d ranges never worked reliably on-device and
  were removed outright rather than left as dead code.
- **History is fetched continuously, not on tap.** `refresh_task()` refills
  `net/history_cache.c` (PSRAM) every 5 min; opening a chart is a synchronous cache
  read.
- **Response buffers** are `heap_caps_malloc(MALLOC_CAP_SPIRAM)` per call
  (40 KB / 24 KB) — a real 24h response is ~24 KB; sizing them as `static` arrays
  starved mbedTLS of internal DRAM.
- **Onboard sensors** use a separate ~3s display cadence (cheap label rewrite) but
  the same 5-min history cadence as the cloud tiles; their history is local
  (`onboard_sensor_history.c`), never through `history_cache`.
- **Provisioning**: BLE path sends SenseCAP creds to a custom protocomm endpoint
  *before* Wi-Fi creds (a successful Wi-Fi provision tears down protocomm and
  reboots). Manual path applies creds directly, no BLE.
- **Timezone**: process pinned to `UTC0`; the display adds a cached UTC offset (one
  Open-Meteo `timezone=auto` lookup at boot). Accepted limitation: DST staleness
  until reboot.
- `SENSECAP_MEASUREMENT_ID_MAX` is 20 — must fit `"air_quality"` and the four
  `"indoor_*"` sentinels with their NUL.

```
cd .. && git clone https://github.com/Seeed-Solution/SenseCAP_Indicator_ESP32.git
cd indicator && idf.py set-target esp32s3 && idf.py build
idf.py -p <PORT> flash monitor    # ESP32-S3 port = the CH340 1A86:7523 bridge, not the RP2040's native USB
```

---

## 11 · Server daemons

| | |
|---|---|
| **Location** | `daemons/` |
| **Target** | Ubuntu 26 Server (systemd); pure Python 3 stdlib, runnable on macOS too |
| **Account** | unprivileged `sensecap`, shared by all daemons |
| **Shared dirs** | `/opt/sensecap-weather` (code), `/etc/sensecap-weather` (config), `/var/log/sensecap-weather` (logs), `/var/tmp` (data/status/state) |

### Figure 5 — Daemon pipeline

```mermaid
flowchart LR
    SC[SenseCAP] -->|poll &ge; 360s<br/>next = reading ts + interval| POLL[Poller<br/>sensecap-poller]
    POLL -->|write only on new ts<br/>0644, atomic| FILE[("/var/tmp/SenseCAP.data")]
    FILE -->|read &ge; 10s| WUP[WU Publisher]
    FILE -->|read &ge; 10s| CWP[CWOP Publisher]
    WUP -->|PWS Upload Protocol / HTTPS GET| WU[Weather Underground]
    CWP -->|APRS-IS raw TCP :14580| CWOP[CWOP]
    INC["daemons/include/src shared:<br/>daemon_logging · daemon_status<br/>http_client (not used by CWOP)"]
    ST["per-publisher persisted state /var/tmp:<br/>last-published marker + rain totals<br/>WU: dailyrainin · CWOP: P + p"]
```

The poller is the only SenseCAP client; it schedules its next poll from the
*reading's* timestamp so cadence tracks SenseCAP's own. Publishers are pure
consumers — they never write or delete the data file. A publish failure leaves the
last-published marker untouched so the reading is retried. Installing any daemon
reuses the shared account/dirs; each `uninstall.sh` removes only its own files,
tearing down the shared parts only when no sibling remains.

### Poller (`daemons/poller/`)

Polls `view_latest_telemetry_data` for one device. `poll_interval_seconds` ≥ 360
(enforced). On a *new* reading: atomic write (temp file + `os.replace`, `0644`),
next poll = *reading ts* + interval. Unchanged: no rewrite, next = now + interval.
Error: next = now + interval. Recovers the last timestamp from an existing file on
startup. `--once` for a single cycle. Data envelope:

```json
{ "device_eui": "…", "timestamp": "2026-08-17T12:00:00.000Z",
  "timestamp_ms": 1786968000000, "polled_at": "2026-08-17T12:00:03Z",
  "data": [ /* SenseCAP's own data array, verbatim */ ] }
```

### Weather Underground publisher

Watches the fixed path `/var/tmp/SenseCAP.data` (no override — the contract can't
drift). `check_interval_seconds` ≥ 10 (just a sanity floor). Maps measurements to
PWS fields (`tempf`, `baromin`, `windspeedmph`, `rainin`, `UV`, …). Two derived
fields: `dewptf` (Magnus-Tetens from temp + humidity, omitted if either missing)
and `dailyrainin` (`DailyRainTracker` — increments since local midnight, persisted
to `sensecap-wu-publisher.dailyrain.json`). Light Intensity is omitted (no
reliable Lux→W/m²).

### CWOP publisher

Same file-watching model, but publishes over a **raw APRS-IS TCP socket**
(`cwop.aprs.net:14580`), so it doesn't use the shared `http_client.py` —
`aprs_client.py` reimplements the send/log/track logic. Needs the station position
in its own config (APRS reports carry position inline). `station_id`: a
`CW/DW/EW/FW` ID uses passcode `-1`; a real ham callsign needs the computed
APRS-IS passcode (`--calc-passcode CALL`). Derives `P` (since local midnight) and
`p` (sliding 24h) via `RainAccumulationTracker`, persisted to
`sensecap-cwop-publisher.rain.json`. No dew point (no APRS field). An "unverified"
login is a WARNING, not a failure.

### Common requirements (`daemons/REQUIREMENTS.md`)

- Logs in `/var/log/sensecap-weather/<name>.log`, roll daily on local time,
  inactive files renamed `<name>-YYYYMMDD.log`, max 10 days retained, every line
  timestamped and prefixed `SUCCESS` / `FAILURE` / `ERROR` / `WARNING` / `INFO`.
- All URL requests logged with credentials in the query string masked to `********`
  (`redact_url()`).
- Status JSON persisted after every state change: last started, last error +
  detail, request counts (handled / succeeded / failed), time since last success /
  failure, and full paths to executable / active log / `.ini` (reported whether or
  not they exist, honouring env overrides).
- `scripts/<name>-{start,stop,restart,status}.sh` wrap `systemctl`; `status` also
  prints the daemon's own recorded metrics via `status_report.py` reading the
  status file directly.
- Installers prompt for credentials, are idempotent about shared resources, and
  roll back on failure.

### Local run pattern

```
SENSECAP_POLLER_CONFIG=/path/poller.ini SENSECAP_POLLER_LOG_DIR=/tmp/log \
  python3 daemons/poller/src/poller.py --once
# each daemon: python3 -m unittest discover -s daemons/<component>/tests -v
```

---

## 12 · Build / test reference

| Target | Regenerate project | Compile-check | Tests |
|---|---|---|---|
| Apache | — | `python3 -m py_compile apache/cgi-bin/*.py` | `python3 -m unittest discover -s apache/tests -v` |
| iOS | `cd ios && xcodegen generate` | `xcodebuild -scheme SenseCAP_Weather -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build` | `xcodebuild -scheme SenseCAP_Weather -destination 'platform=iOS Simulator,name=iPhone 17' test` |
| watchOS | `cd ios && xcodegen generate` | `xcodebuild -target "SenseCAP_Weather Watch App" -destination 'generic/platform=watchOS' CODE_SIGNING_ALLOWED=NO build` | `xcodebuild -scheme "SenseCAP_Weather Watch App" -destination 'platform=watchOS Simulator,…' test` |
| macOS | `cd macos && xcodegen generate` | `xcodebuild -target SenseCAP_Weather -sdk macosx CODE_SIGNING_ALLOWED=NO build` | `xcodebuild -scheme SenseCAP_Weather -sdk macosx test` |
| Windows | — (plain `.csproj`) | `dotnet build windows/SenseCAP_Weather/SenseCAP_Weather.csproj` | `dotnet test windows/SenseCAP_WeatherTests/SenseCAP_WeatherTests.csproj` |
| Android | — (Gradle) | `cd android && ./gradlew assembleRelease` | `./gradlew testDebugUnitTest`; `./gradlew connectedDebugAndroidTest` (emulator) |
| Indicator | `idf.py set-target esp32s3` | `idf.py build` | — (verified on hardware; `-Wall -Wextra` clean on touched files) |
| Daemons | — | `python3 -m py_compile daemons/**/src/*.py` | `unittest discover` per component (include, poller, WU, CWOP) |

> **Signing** — Apple test targets: **omit** `CODE_SIGNING_ALLOWED=NO` — the
> Keychain/Credentials tests need a signed bundle, and Simulator automatic signing
> needs no paid account. Compile-checks keep it.

---

## 13 · Maintenance playbook

Because logic is duplicated, a behaviour change touches many files. The lists below
are the "apply everywhere" checklists.

### Add / change a measurement ID

| Platform | File(s) |
|---|---|
| Apache | `_measurements.py` (`MEASUREMENT_LABELS`, `_PRIORITY`, `ICON_KEYS`) |
| iOS / macOS / watchOS | `Models/Measurement.swift` (`all`, `priority`) |
| Windows | `Models/MeasurementInfo.cs` |
| Android | `models/Measurement.kt` (+ an icon in `ui/Icons.kt`, a label in all eight `strings.xml`) |
| Indicator | `format/measurement.c` (`kKnownMeasurements`) |
| Daemons (if publishable) | `publishers/*/src/unit_conversion.py` mapping tables |

### Add / change a display unit

- Apache: `_weather_readings.py` (converter dicts) + `_unit_preferences.py` (option
  set) + the picker markup in `current_weather.py`.
- Apple: `Formatting/UnitPreferences.swift` (enum case + `convert` + label/symbol) +
  `Formatting/UnitConversion.swift` + the picker in `Views/SettingsView.swift`.
  watchOS: no picker, but keep `UnitPreferences.swift` in sync so a pushed value
  resolves.
- Windows: `Formatting/UnitPreferences.cs` + `UnitConversion.cs` +
  `Views/SettingsWindow.xaml`.
- Android: `formatting/UnitPreferences.kt` + `formatting/UnitConversion.kt` +
  `UnitsScreen` in `ui/SettingsScreens.kt` + the unit's name in all eight
  `strings.xml`.
- Indicator: `format/unit_conversion.c` + `format/unit_preferences.c` + a row in
  `ui/settings_screen.c` + NVS enum in `storage/unit_preferences_store.c`.
- Forecast cards honour Temperature + Wind only — update `ForecastUnitConversion`
  (Swift) / `Forecast.cs` / `models/Forecast.kt` too.

### Recurring hazards

| Area | Trap |
|---|---|
| SenseCAP errors | App-level errors are HTTP 200 with `code != "0"`. Always check `code`. |
| `list_telemetry_data` | Response is a positional tuple-of-arrays, not an object — walk it dynamically, don't try to decode it. |
| Rain `4213` | Never display the raw value on a human surface. Rolling window only; omit on fetch failure. |
| Air Quality / forecast location | Always the SenseCAP station position (except CWOP daemon). No phone GPS on the dashboard. |
| iOS build | `-scheme` + `-destination` only. Never `-target`, never bare `-sdk`. |
| Indicator boot order | display → onboard sensor → network stack → connect. `idle_screen_init()` after the dashboard loads. HTTPS on an 8 KB task. |
| Indicator buffers | PSRAM (`heap_caps_malloc`), not `static` — internal DRAM is shared with mbedTLS. |
| Windows theme | Palette in code, per-`Window` `Background` attribute. Never an implicit Window style. |
| Android release build | R8 strips what reflection needs: test the release APK; keep rules in `proguard-rules.pro`. Debug and release are signed differently, so switching needs an uninstall (which clears credentials). |
| Android signing | `android/keystore.properties` + keystore are gitignored and irreplaceable: a different key means phones refuse the update. |
| Daemon data file | Fixed path, no env override, atomic write, world-readable. Publishers read only. |
| Daemon uninstall | Removes only its own files; shared account/dirs go only when no sibling `sensecap-*.service` remains. |

### Repo conventions

- Every function documents purpose / args / return ranges; every constant its
  meaning / range; every static its purpose — all languages. The Indicator tree is
  fully done; iOS/macOS/watchOS, Apache and daemons still have a retroactive pass
  outstanding.
- No commits without an explicit request; no merges into `main` without an
  explicit request each time; no `Co-Authored-By` trailer; commit messages carry a
  title plus a body recap.
- Each daemon directory also has a `REQUIREMENTS.md` spelling out binding
  constraints a change must keep satisfying.
