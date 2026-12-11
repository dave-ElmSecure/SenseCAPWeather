# Android app — design

**Date:** 2026-12-11
**Status:** approved 2026-12-11, with the amendments below

## Intent

A native Android phone app for SenseCAP Weather, with the same features as the
iOS app, so the project covers Android users alongside iPhone, Mac,
Windows, the web and the Indicator. The user asked for "an Android app for this",
said third-party libraries are fine on Android, and asked for the best available
substitute wherever Android has no equivalent of an iOS feature.

## Amendments at approval

- **Third-party libraries are a documented exception on Android.** Every doc
  that says "no third-party dependencies" (CLAUDE.md, README.md,
  docs/DESIGN.md's governing rule 5 and front table, the platform READMEs that
  repeat it) is updated to say Android uses third-party libraries, naming them.
- **Attribution.** `android/README.md` has a "Third-party software" section
  listing each library, its author, licence and link. The app's About screen
  lists the same, with the licence texts, and the OpenStreetMap and RainViewer
  credits stay on the radar map. `PRIVACY.md` names the services the Android
  app talks to.
- **The build output is an APK** (not an Android App Bundle).
  `./gradlew assembleRelease` writes an installable APK, signed with a release
  key from `android/keystore.properties` (gitignored) when it exists and with
  the debug key otherwise. `scripts/release/build_release.sh` adds a
  `SenseCAP-Weather-<version>-Android.apk` download, with the Android
  `versionName` checked against the release version like the Windows and
  Indicator versions are.

## Goals

The iOS app (`ios/SenseCAP_Weather/`) is the reference. The Android app matches
its user-visible behaviour:

- **Onboarding:** Device EUI, App ID, API key, checked with a live SenseCAP
  request before they're saved. A Reset action in Settings returns to onboarding.
- **Dashboard:** tiles in an adaptive grid, using the iOS measurement table and
  priority order. Includes the rolling 24h rain rule (`4213` never shown raw),
  24h low/high, 3-hour trends, feels-like, the Air Quality tile and station
  warnings (stale, offline, battery). Also NWS alert banners with a detail
  sheet, and the device name as a subtitle. Pull to refresh, plus an automatic
  refresh every 5 minutes.
- **History chart** for every tile, including Air Quality: 24h/7d/30d, smoothed
  line, Min/Max, pinch-zoom and scroll, crosshair. For rain, it plots the
  trailing 24h totals with "Total for period shown" recomputed on every
  zoom/scroll, and the y-axis anchored at 0.
- **Station cards:** Sun & Moon, Derived, Records (per-device daily summaries
  kept on the device, backfilled up to 90 days, 3 days per refresh), Wind Rose
  (24h / 1 week / 1 month, remembered), Radar (RainViewer, animated).
- **Forecast pages:**
  - Forecast: 7-day grid for the station's position; tap a day for its 24 hours.
    AQI on cards where Open-Meteo's horizon reaches.
  - Local Forecast: the same layout for the phone's own location.
  - Both use NWS first and fall back to Open-Meteo.
  - Dashboard → Forecast → Local Forecast are swipeable pages.
- **Settings:** Appearance (Light/Dark/System), Units (Temperature,
  Pressure, Wind Speed including smoots per fortnight; defaults °F / inHg /
  knots), Tile Order (drag, show/hide, reset), Add SenseCAP Indicator, Change
  Device / Credentials, About.
- **Home-screen widgets:** small and medium sizes, refreshed every 15 minutes,
  showing the same fields as the iOS widget.
- **Indicator pairing over BLE:** the same protocol and payload as
  `IndicatorProvisioningClient.swift`, so the Indicator firmware needs no change.
- **Translations:** French, German, Spanish, Italian, Dutch, pt-BR and pt-PT,
  following the system language with English as the fallback.
- **Unit tests** for the same model, formatting and networking logic the iOS
  suite covers, using the same reference values (USNO sun times, NWS charts,
  FAO-56 examples).

## Non-goals

- Wear OS app or watch complications.
- Google Play submission, store listing, screenshots, or an App Bundle. Play
  submission can come later as its own piece of work.
- Shared code with any other platform. It follows the project's
  "duplicate rather than share" rule: domain logic is re-expressed in Kotlin,
  file for file against the Swift.
- Tablet- or foldable-specific layouts beyond what the adaptive grid gives.

## Anti-goals (failure even if it "works")

- Showing the raw `4213` value anywhere.
- Using the phone's location for anything other than the Local Forecast page.
- Numbers or behaviour that disagree with the iOS app or web page for the same
  station: units, rounding, trend thresholds, record maths, alert filtering.
- Credentials stored in plain text.
- Hammering RainViewer. The radar must respect its 500 requests per minute per
  IP limit and the 429 back-off, as iOS does.

## Constraints

- Lives in `android/`, alongside the other platforms. Gradle (Kotlin DSL) is the
  source of truth, with no generated project files to keep in sync.
- Toolchain on this Mac: Android Studio with its bundled JDK
  (`/Applications/Android Studio.app/Contents/jbr`), SDK platform 37,
  build-tools 36, and an emulator AVD `Medium_Phone_API_37.0`. Gradle
  builds run from the command line with `JAVA_HOME` pointed at that JDK.
- The repo's verbose-commenting standard applies: every function documents
  purpose, args and return ranges; every constant its meaning and range.
- Every user-visible string gets all seven translations.
- The NWS `User-Agent` is `SenseCAPWeather-Android/1.0`, following the other
  apps' pattern.

## Approaches considered

1. **Native Kotlin + Jetpack Compose (chosen).** It's the current standard for
   Android UI, and it maps closely to SwiftUI: state-driven screens,
   `HorizontalPager` for the three pages, bottom sheets for detail views. The
   Kotlin port can sit file for file against the Swift, as Windows does against
   macOS. Libraries are allowed, so it can use the mainstream ones.
2. **Kotlin Multiplatform sharing logic with iOS.** Rejected: it breaks the
   project's deliberate "each target independent, duplicate rather than share"
   rule, and would drag the iOS build into Gradle.
3. **Flutter or React Native.** Rejected: a second, non-native UI stack the
   repo has no other use for, and home-screen widgets and BLE provisioning
   would still need native Android code.

The user handed over the "how", so this is a call, not something they picked.

## Technical decisions (calls made, correctable)

| Concern | Choice | Why |
|---|---|---|
| Language / UI | Kotlin, Jetpack Compose, Material 3 | Standard, closest to SwiftUI |
| Min / target SDK | minSdk 29 (Android 10), target and compile 37 | Covers almost all active devices; 37 is what's installed |
| Application ID | `org.davemercer.sensecapweather` | Android IDs can't contain the hyphen the Apple IDs use |
| Concurrency | Kotlin coroutines + `StateFlow` view models | One view model per screen, mirroring each SwiftUI view's own async work |
| HTTP | OkHttp, with `kotlinx.serialization` for regular JSON and `org.json` for walking `list_telemetry_data`'s tuple-of-arrays shape | Same split as iOS (`Codable` vs `JSONSerialization`). The client takes an injectable `OkHttpClient` for tests |
| Credentials | EUI in DataStore. App ID and API key encrypted with an AES-GCM key held in the Android Keystore, with the ciphertext in DataStore | `EncryptedSharedPreferences` is deprecated; this is the same idea without it |
| Settings | Preferences DataStore, using the same key names as iOS `@AppStorage` (`appTheme`, `tileOrder`, `hiddenTiles`, `windRoseRange`, unit keys) | Keeps the docs aligned |
| History chart | Hand-drawn Compose `Canvas` chart | Needs Catmull-Rom smoothing, a y-axis pinned at 0 for rain, and a callback with the visible window so "Total for period shown" can be recomputed. Chart libraries make the last one awkward |
| Radar map | osmdroid (OpenStreetMap tiles, no API key) with a custom overlay drawing RainViewer frames from an in-memory tile cache | Android has no built-in map. Google Maps needs an API key and Play Services. The custom overlay mirrors the iOS `RadarOverlay`/`RadarTileStore` design (prefetch, only advance to complete frames, zoom-7 upscaling, 30 s retry, 429 pause, "Waiting for radar data" banner) |
| Local Forecast location | Platform `LocationManager` through `LocationManagerCompat.getCurrentLocation`, coarse location permission requested only on that page | No Play Services dependency |
| Widgets | Jetpack Glance app widget, refreshed by WorkManager every 15 minutes | Android's equivalent of WidgetKit. It's the same app process, so it reads credentials directly with no handover item (no `WidgetConfig` equivalent needed) |
| Indicator pairing | Espressif's `esp-idf-provisioning-android` library (Security 1, the same proof-of-possession, custom endpoint `sensecap-creds`, the same JSON payload including the language tag) | The same reasoning that picked ESPProvision on iOS: Espressif's official client for its own protocol |
| Translations | `res/values-{fr,de,es,it,nl,pt-rBR,pt-rPT}/strings.xml` | Android needs resource names, so strings can't be keyed by their English text as the repo rule says. Names are derived from the English text and the default `values/strings.xml` holds the English, so a missing translation still shows English, which is the rule's intent. Plurals use `<plurals>` |
| Tests | JUnit 4 on the JVM for models, formatting and networking (OkHttp `MockWebServer`). One instrumented test class on the emulator for the Keystore credential store | JVM tests are fast and cover almost everything; only the Keystore needs a device |
| Theme | Material 3, dynamic colour off, Light/Dark/System from Settings | Consistent look with the other platforms rather than wallpaper-tinted |
| Icons | Material Symbols, mapped from the iOS SF Symbol choices per measurement and forecast condition | Nearest equivalent; Windows did the same with emoji |

## Layout

```
android/
  settings.gradle.kts, build.gradle.kts, gradle/libs.versions.toml, gradlew
  app/src/main/java/org/davemercer/sensecapweather/
    models/       ← ios Models/ (Measurement, Reading, RainAccumulation, Trend,
                    FeelsLike, StationStatus, NWSAlert, AirQuality, Forecast,
                    Astronomy, DerivedValues, RecordsStore, WindRose, TileOrder,
                    Severity, DevicePosition, Credentials/CredentialsStore,
                    KeystoreCipher, AppTheme, LocationProvider)
    networking/   ← ios Networking/ (SenseCAPClient, AirQualityClient, NWSClient,
                    NWSAlertsClient, OpenMeteoForecastClient, ForecastService,
                    RainViewerClient, IndicatorProvisioningClient)
    formatting/   ← ios Formatting/ (UnitPreferences, UnitConversion, ReadingFormatter)
    ui/           ← ios Views/ (one file per SwiftUI view, same names)
    widget/       ← Glance widget + WorkManager worker
  app/src/test/   ← JVM tests mirroring SenseCAP_WeatherTests/
  app/src/androidTest/ ← Keystore credential test
  README.md
```

## Build and verification

- Build: `cd android && ./gradlew assembleDebug`
- Unit tests: `./gradlew testDebugUnitTest`
- Instrumented: `./gradlew connectedDebugAndroidTest` with the emulator running
- Run it on the `Medium_Phone_API_37.0` emulator against the real station and
  compare with the iOS simulator and web page side by side: same tiles, values,
  trends, cards and forecast.
- Indicator pairing and real BLE can't be checked on the emulator. That piece
  needs a physical Android phone and the Indicator, and the README will say
  it's unverified until then.

## Documentation to update

`android/README.md` (full design, following the shape of the iOS README), plus
CLAUDE.md (a commands section and the architecture list), README.md (platform
table), docs/DESIGN.md (lineage, credential table, build table, the
maintenance-playbook rows for "add a measurement/unit"), USING.md and PRIVACY.md
(Android setup and what's sent where).

## Build order

Each milestone leaves a working app:

1. Gradle skeleton, onboarding, credential store, dashboard tiles with
   units, rolling rain, refresh
2. History chart (including the rain specifics)
3. Low/high, trends, feels-like, station warnings, Air Quality tile, NWS
   alerts, device subtitle
4. Forecast and Local Forecast pages, with the pager
5. Station cards: Sun & Moon, Derived, Records, Wind Rose, then Radar
6. Settings: Appearance, Units, Tile Order, About, Reset
7. Glance widget
8. Indicator pairing
9. Translations
10. Docs, attribution, and the APK in `build_release.sh`

## Left to the builder

Exact library versions (latest stable that supports compile SDK 37); Compose
layout details; how each SF Symbol maps to a Material Symbol; the app icon,
redrawn as an adaptive icon from `ios/.../AppIcon.appiconset`.
