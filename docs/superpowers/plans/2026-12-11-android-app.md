# Android App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A native Android app in `android/` with the iOS app's features. It builds to an installable APK.

**Architecture:** A file-for-file Kotlin port of `ios/SenseCAP_Weather/` (`Models/`, `Networking/`, `Formatting/` → `models/`, `networking/`, `formatting/`), with Jetpack Compose screens in `ui/` mirroring `Views/`. The iOS source is the reference implementation, and the iOS tests are the reference test suite. Each Kotlin file ports its Swift namesake's types, constants, thresholds and doc comments, and each test class ports its Swift namesake's cases and expected values.

**Tech Stack:** Kotlin, AGP 9.x (built-in Kotlin), Gradle 9.6.1 wrapper, Jetpack Compose + Material 3, coroutines/StateFlow, OkHttp + MockWebServer, kotlinx.serialization, org.json, DataStore, Android Keystore, osmdroid, Glance + WorkManager, Espressif `esp-idf-provisioning-android`, JUnit 4.

**Spec:** `docs/superpowers/specs/2026-12-11-android-app-design.md`

## Global Constraints

- `applicationId` / package: `org.davemercer.sensecapweather`. minSdk 29, compileSdk/targetSdk 37.
- Build: `cd android && ./gradlew assembleDebug` / `assembleRelease`, with `JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"`. The output is an APK. Release builds are signed from `android/keystore.properties` (gitignored) if present, otherwise with the debug key.
- NWS `User-Agent`: `SenseCAPWeather-Android/1.0`.
- SenseCAP host `https://sensecap.seeed.cc/openapi`, HTTP Basic auth `appId:apiKey`. Always check `code == "0"`.
- `4213` is never shown raw; the rolling 24h total is omitted if its fetch fails.
- Units default to °F / inHg / knots. Settings keys are the same names as iOS `@AppStorage`.
- Every function documents purpose, args and return ranges; every constant its meaning and range (repo standard).
- Every user-visible string goes in `values/strings.xml` plus `values-{fr,de,es,it,nl,pt-rBR,pt-rPT}`.
- No commits unless the user asks (user rule). Work happens on branch `feature/android-app`.

## Review Focus

1. **A SenseCAP app-level error returned as HTTP 200 with `code != "0"`** (bad key) → onboarding shows SenseCAP's `msg` and nothing is saved. Test: `SenseCAPClientTest.appLevelErrorThrows` (Task 2).
2. **Station with no position on SenseCAP** → no Air Quality tile, no alerts, no Sun & Moon, and the Forecast page shows "Forecast unavailable"; no crash. Test: `DevicePositionTest.missingPositionIsNull` (Task 2) + a view-model test in Task 4.
3. **Rain counter reset mid-window** → the total is never negative, and the chart's newest point equals the tile. Ported `RainAccumulationTest` (Task 2), plus `trailingTotalsNewestEqualsRollingTotal`.
4. **Process death / app relaunch with saved credentials** → goes straight to the dashboard, and the Keystore decrypt works. Instrumented `CredentialsStoreTest.roundTripSurvivesNewInstance` (Task 1).
5. **RainViewer 429** → all tile fetches pause for Retry-After; failed tiles wait 30 s. Ported `RadarTileStoreTest` (Task 6).

---

### Task 1: Gradle skeleton, credential store, onboarding

**Files:** `android/{settings.gradle.kts,build.gradle.kts,gradle.properties,gradle/libs.versions.toml,gradlew,gradle/wrapper/*,.gitignore}`, `android/app/build.gradle.kts`, `AndroidManifest.xml`, `MainActivity.kt`, `models/{Credentials,KeystoreCipher,AppTheme}.kt`, `ui/{OnboardingScreen,SetupGuideScreen,Theme}.kt`, `app/src/androidTest/.../CredentialsStoreTest.kt`, `app/src/test/.../AppThemeTest.kt`

**Interfaces:**
- Produces: `data class Credentials(deviceEUI: String, appID: String, apiKey: String)`. `class CredentialsStore(context)` with `load(): Credentials?`, `save(Credentials)`, `clear()` and `val credentials: StateFlow<Credentials?>`. `enum class AppTheme { LIGHT, DARK, SYSTEM }`. `class SettingsRepository(context)` exposing `Flow`s and setters for `appTheme`, unit keys, `tileOrder`, `hiddenTiles`, `windRoseRange`.

- [ ] Write the Gradle files with a wrapper for 9.6.1, apply the AGP application and Compose plugins, and add a release `signingConfig` that reads `keystore.properties` (else the debug key). Add `android/.gitignore` with `build/`, `.gradle/`, `local.properties`, `keystore.properties`, `*.jks`.
- [ ] Port `CredentialsTests.swift`/`KeychainStoreTests.swift` as the instrumented `CredentialsStoreTest`: save → new instance → load equals; clear → null; `roundTripSurvivesNewInstance`.
- [ ] Implement `KeystoreCipher` (AES/GCM/NoPadding, a Keystore alias `sensecap_credentials`, IV prepended, Base64) and `CredentialsStore` (DataStore).
- [ ] Port `OnboardingView.swift` + `SetupGuideView.swift`. Verify with the live `fetchLatestReadings()` from Task 2 before saving.
- [ ] Verify: `./gradlew assembleDebug` succeeds. `connectedDebugAndroidTest` passes on `Medium_Phone_API_37.0`.

### Task 2: Domain models, formatting, SenseCAP client

**Files:** `formatting/{UnitPreferences,UnitConversion}.kt` (with `ReadingFormatter`), `models/{Measurement,Reading,Severity,DevicePosition,RainAccumulation,Trend,FeelsLike,StationStatus}.kt`, `networking/{SenseCAPClient,SenseCAPModels}.kt`. Tests: the ports of `UnitConversionTests`, `MeasurementInfoTests`, `ReadingTests`, `DevicePositionTests`, `RainAccumulationTests`, `TrendTests`, `FeelsLikeTests`, `StationStatusTests`, `SenseCAPModelsTests` and `SenseCAPClientTests` (using MockWebServer in place of MockURLProtocol).

**Interfaces:**
- Produces: `SenseCAPClient(credentials, http: OkHttpClient = default, baseUrl = HOST)` with the suspend functions `fetchLatestReadings(): List<Reading>`, `fetchHistory(measurementID, range: HistoryRange, leadInSeconds: Long = 0): List<HistoryPoint>`, `fetchDailySummary(): DailySummary`, `fetchDeviceInfo(): DeviceInfo`, `fetchStationStatus(): StationStatus` and `fetchWindRose(range): WindRoseData`. `parseDeviceInfo(json, deviceEUI)` is a pure function. `SenseCAPException(code, msg)`. The names, fields and enums otherwise match the Swift.

- [ ] Port each test file first. Run `./gradlew testDebugUnitTest`; expect compile failures.
- [ ] Port each source file. `list_telemetry_data` and `view_devices` are walked with `org.json`; `view_latest_telemetry_data` is decoded with kotlinx.serialization.
- [ ] Add `trailingTotalsNewestEqualsRollingTotal` and `appLevelErrorThrows` (HTTP 200, `{"code":"11","msg":"bad key"}` → `SenseCAPException` with msg "bad key").
- [ ] Run `./gradlew testDebugUnitTest`; all pass.

### Task 3: Dashboard and history chart

**Files:** `ui/{HomeScreen,DashboardScreen,DashboardViewModel,TileView,TileMetrics,SeverityBadge,HistoryChartScreen,HistoryChartViewModel,LineChart}.kt`, `models/TileOrder.kt` + `TileOrderTest`.

**Interfaces:**
- Consumes: Task 2 client and models, and Task 1 `SettingsRepository`.
- Produces: `HomeScreen` with a 3-page `HorizontalPager`. `DashboardViewModel.state: StateFlow<DashboardState>` (readings, summary, status, warnings, aq, alerts, deviceName, error, refreshing). `LineChart(points: List<ChartPoint>, smooth = true, yFromZero: Boolean, onVisibleRangeChanged: (Instant, Instant) -> Unit)`.

- [ ] Port `TileOrderTests` → `TileOrderTest`; implement `TileOrder`.
- [ ] Dashboard: an adaptive `LazyVerticalGrid` (min cell 160 dp), pull to refresh (`PullToRefreshBox`), a 5-minute refresh while the screen is resumed, station-warning banners re-checked every 60 s, and a ⋯ menu leading to Settings.
- [ ] Chart: a Canvas with Catmull-Rom path, pinch zoom and drag pan (`transformable`), long-press crosshair, Min/Max, and the 24h/7d/30d segmented buttons. For rain: `trailingTotals` with lead-in, the y-axis from 0, and "Total for period shown" via `RainAccumulation.total(from, in)` on every visible-range change.
- [ ] Verify on the emulator with real credentials: tiles, values and units match the iOS simulator; tapping a tile opens the chart.

### Task 4: Air Quality, NWS alerts, forecasts

**Files:** `models/{AirQuality,NWSAlert,Forecast,LocationProvider}.kt`, `networking/{AirQualityClient,NWSClient,NWSAlertsClient,OpenMeteoForecastClient,ForecastService}.kt`, `ui/{AirQualityTileView,NWSAlertViews,ForecastScreen,LocalForecastScreen,ForecastCards}.kt`. Tests: the ports of `AirQualityTests`, `NWSAlertTests`, `ForecastTests`, `AirQualityClientTests`, `NWSClientTests`, `NWSAlertsClientTests`, `OpenMeteoForecastClientTests` and `ForecastServiceTests`.

**Interfaces:**
- Produces: `ForecastService(http).fetchHourly(lat, lon, hours = 24)` and `fetchDaily(lat, lon)`, with an NWS → Open-Meteo fallback on any non-cancellation error. `LocationProvider(context).currentLocation(): Pair<Double, Double>` throws `LocationError`.

- [ ] Port the tests, then the sources. Run `testDebugUnitTest`; all pass.
- [ ] Add `ACCESS_COARSE_LOCATION`, requested only from `LocalForecastScreen`.
- [ ] Verify on the emulator: the AQ tile and its chart, the forecast grid and day sheet, and Local Forecast with an emulator location set outside the US (the Open-Meteo path).

### Task 5: Station cards (Sun & Moon, Derived, Records, Wind Rose)

**Files:** `models/{Astronomy,DerivedValues,RecordsStore,WindRose}.kt`, `ui/StationCards.kt`. Tests: the ports of `AstronomyTests`, `DerivedValuesTests`, `RecordsStoreTests` (temp dir + MockWebServer), `WindRoseTests` and `WindRoseCardDisplayTests`.

- [ ] Port the tests, then the sources. `RecordsStore` writes one JSON file per device under `filesDir/records/`.
- [ ] Verify: all pass; the cards match iOS for the same station.

### Task 6: Radar

**Files:** `networking/RainViewerClient.kt`, `ui/{RadarCard,RadarOverlay,RadarTileStore,RadarTiles}.kt`. Tests: the ports of `RadarTilesTests` and `RadarTileStoreTests`.

- [ ] Port the tests, then `RadarTiles` (zoom-7 cap and upscaled crop source) and `RadarTileStore` (in-memory cache, 30 s retry, 429 pause).
- [ ] `RadarCard`: an osmdroid `MapView` in `AndroidView`, centred on the station. A custom `Overlay.draw` paints the current frame from the store, animated every 0.7 s, advancing only when a frame's tiles are complete. Add Pause/Play, the "Weather data by RainViewer" credit, osmdroid's OSM attribution, and a "Waiting for radar data from RainViewer…" banner after 1 s. Set osmdroid's user agent to the app ID.
- [ ] Verify: tests pass; the radar animates on the emulator.

### Task 7: Settings, About, Reset

**Files:** `ui/{SettingsScreen,AboutScreen,LicensesScreen}.kt`, `app/src/main/assets/licenses/*.txt`.

- [ ] Appearance, Units (all options including smoots per fortnight), Tile Order (drag reorder + show/hide switches + Reset to Default), Add SenseCAP Indicator (Task 9), About (version, links, a "Third-party software" list → `LicensesScreen` showing each licence text), and Change Device / Credentials (confirm → `CredentialsStore.clear()`, records kept).
- [ ] Verify: the theme switches live; a unit change re-renders tiles and charts without refetching.

### Task 8: Home-screen widget

**Files:** `widget/{WeatherWidget,WeatherWidgetReceiver,WidgetRefreshWorker}.kt`, `res/xml/weather_widget_info.xml`.

- [ ] A Glance widget at small (temp, humidity, wind) and medium (plus rain, pressure, UV, sunrise/sunset) sizes. A WorkManager periodic job every 15 min fetches the readings and updates it. Without credentials it shows "Open SenseCAP Weather to set up". Tapping opens the app.
- [ ] Verify: add it on the emulator home screen; it shows data.

### Task 9: Indicator pairing

**Files:** `networking/IndicatorProvisioningClient.kt`, `ui/AddIndicatorScreen.kt`, manifest BLE permissions (`BLUETOOTH_SCAN` with `neverForLocation`, `BLUETOOTH_CONNECT`, plus the legacy permissions with maxSdk 30).

- [ ] Port `IndicatorProvisioningClient.swift` onto `ESPProvisionManager`: BLE scan by the same name prefix, Security 1, PoP `abcd1234`, `sendDataToCustomEndPoint("sensecap-creds", sameJsonPayload)` **before** `provision(ssid, pass)`, and a language tag from `Locale` mapped to `en/fr/de/es/it/nl/pt-BR/pt-PT`.
- [ ] Verify: it builds. A JVM test checks the payload JSON matches the Swift payload shape. Mark it hardware-unverified in the README.

### Task 10: Translations

- [ ] Every string from Tasks 1–9 gets its seven translations, reusing the wording of `ios/Localization/Localizable.xcstrings` where the English matches. Compass points are localised at display time, as in `MeasurementInfo.localizedCompassPoint`. Plurals for the Records footer.
- [ ] Verify: a JVM test parses every `values-*/strings.xml` and asserts the same key set as `values/strings.xml`. Switch the emulator to French and spot-check.

### Task 11: Docs, attribution, release APK

- [ ] `android/README.md`: setup, build (APK paths), architecture, every iOS-README section's Android equivalent, a "Third-party software" table (library, author, licence, link), and translations.
- [ ] Update CLAUDE.md (an Android commands section, the architecture list, and the third-party exception), README.md (platform table, Android third-party note), docs/DESIGN.md (rule 5 → exceptions on iOS and Android, lineage, credential/build tables, playbook rows), USING.md, and PRIVACY.md (the services Android talks to, including OSM tiles).
- [ ] `scripts/release/build_release.sh` + README: build `assembleRelease`, copy it to `SenseCAP-Weather-<version>-Android.apk`, add it to `SHA256SUMS.txt`, and check `versionName` in `android/app/build.gradle.kts` against `MARKETING_VERSION`.
- [ ] Verify: `./gradlew assembleRelease testDebugUnitTest` succeeds, and the APK installs on the emulator via `adb install`.
