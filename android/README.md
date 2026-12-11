# Android implementation

A native Android app (Kotlin, Jetpack Compose, Material 3) ported from the iOS
app in `ios/`: the same tile dashboard, history charts, station cards (Sun &
Moon, Derived, Records, Wind Rose, Radar), NWS forecast and alerts, Local
Forecast, Settings, home-screen widget and SenseCAP Indicator pairing. Like
every other platform target it's an **independent** client: it talks to the
SenseCAP, NWS, Open-Meteo and RainViewer APIs directly, with no server in
between (see the root [CLAUDE.md](../CLAUDE.md)'s "Architecture").

**Unlike the other platforms, the Android app uses third-party libraries.**
Android has no built-in map view, Bluetooth provisioning client or modern
HTTP client, so the app uses OkHttp, osmdroid, Espressif's provisioning
library and a few others. They're all open source and listed, with their
licences, under [Third-party software](#third-party-software) below. The app
also shows them under Settings → About → Third-Party Licences.

The build output is an **APK**, not an Android App Bundle.

## Setup

1. Install [Android Studio](https://developer.android.com/studio). Its
   bundled JDK and SDK (platform 37, build-tools 36) are all the command-line
   build needs.
2. Build an APK:
   ```
   cd android
   export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"   # macOS
   ./gradlew assembleRelease      # → app/build/outputs/apk/release/app-release.apk
   ./gradlew assembleDebug        # → app/build/outputs/apk/debug/app-debug.apk
   ```
   Or open `android/` in Android Studio and press Run.
3. Install it on a phone (Android 10 or later) with
   `adb install -r app/build/outputs/apk/release/app-release.apk`, or copy the
   APK to the phone and open it (allow "install unknown apps" for whichever
   app opens it).
4. On first launch the app asks for your station's Device EUI, SenseCAP
   Application ID and API Key (the same credentials as the iOS/macOS/Windows
   apps and `apache/config/config.ini`). It checks them with a live request
   before saving them.

`android/local.properties` (written by Android Studio, gitignored) holds the
SDK path. Without Android Studio, set `sdk.dir=` in that file or export
`ANDROID_HOME`.

### Release signing

`./gradlew assembleRelease` signs the APK with the key described in
`android/keystore.properties`. That file and every `*.jks`/`*.keystore` are
gitignored and must never be committed. Its format:

```
storeFile=release.jks          # relative to android/, or an absolute path
storePassword=…
keyAlias=…
keyPassword=…                  # for a PKCS12 keystore, the same as storePassword
```

To make a key: `keytool -genkeypair -v -keystore android/release.jks
-keyalg RSA -keysize 4096 -validity 10000 -alias sensecap-weather`. Keep the
keystore and its passwords safe: every later version must be signed with the
same key, or phones refuse to install it as an update.

Without `keystore.properties`, a release build falls back to the local debug
key and Gradle prints a warning, so a fresh clone still builds. The GitHub
release script (`scripts/release/build_release.sh`) refuses to build without
it. To check which key signed an APK:
`$ANDROID_HOME/build-tools/<version>/apksigner verify --print-certs <apk>`.

Release builds are shrunk with R8 (`isMinifyEnabled`/`isShrinkResources`).
The keep rules for what is reached by reflection (kotlinx.serialization,
EventBus subscribers, the ESP SDK's protobuf messages, Tink) are in
`app/proguard-rules.pro`. After changing dependencies, test the **release**
APK, not just the debug one: R8 problems only show up there.

## Relationship to the iOS app

The code mirrors `ios/SenseCAP_Weather/` file for file, the way the Windows
app mirrors macOS:

| iOS | Android (`app/src/main/java/org/davemercer/sensecapweather/`) |
|---|---|
| `Models/` | `models/` |
| `Networking/` | `networking/` |
| `Formatting/` | `formatting/` |
| `Views/` | `ui/` (one Compose file per SwiftUI view, mostly the same names) |
| `Widgets/Shared/WeatherWidget.swift` | `widget/` |
| `Networking/IndicatorProvisioningClient.swift`, `Views/AddIndicatorView.swift` | `indicator/` |
| `SenseCAP_WeatherTests/` | `app/src/test/` (JVM) and `app/src/androidTest/` (on a device) |

The domain logic, the numbers it produces and the rules behind them are the
iOS app's, re-expressed in Kotlin with the same reference values in the
tests. That covers the measurement table and tile priority, unit conversions
and rounding, the rolling 24-hour rain total (measurement `4213` is never
shown raw), trends, feels-like, station warnings, NWS alert filtering,
forecast grids, Air Quality, Sun & Moon, the derived values, Records maths,
the wind rose and radar tiling. [`ios/README.md`](../ios/README.md) is the
full design for all of it. This file only covers what's different on
Android.

### What's different, and why

- **Navigation.** Dashboard, Forecast and Local Forecast are three swipeable
  pages (`HorizontalPager`), like iOS's paged `TabView`. Settings and its
  sub-pages are full screens with a back arrow. Detail views (history chart,
  a forecast day's hours, an alert) are bottom sheets.
- **Icons.** SF Symbols don't exist on Android. Each measurement and
  forecast condition maps to the nearest Material Symbol (`ui/Icons.kt`).
- **Keychain → Android Keystore.** `models/CredentialsStore.kt` keeps the
  Device EUI in a private preferences file. The Application ID and API key
  are encrypted with AES-GCM under a Keystore key (`sensecap_credentials`)
  that never leaves the device's secure hardware. Nothing is stored in plain
  text.
- **`@AppStorage` → SharedPreferences**, with the same key names as iOS
  (`appTheme`, `tileOrder`, `hiddenTiles`, `windRoseRange`, the unit keys).
  Every screen observes them as `StateFlow`s, so a change shows everywhere
  at once.
- **Swift Charts → a hand-drawn Compose `Canvas`** (`ui/LineChart.kt`):
  Catmull-Rom line and area fill, "nice" axis ticks, pinch-zoom and pan,
  tap-to-select crosshair. It reports the visible window so the rain chart's
  "Total for period shown" follows every zoom and scroll. The y-axis is
  pinned at 0 for rain.
- **MapKit → osmdroid.** The Radar card shows OpenStreetMap's standard tiles
  (no API key) with RainViewer frames drawn by a custom overlay
  (`ui/RadarCard.kt`, `ui/RadarTiles.kt`). The overlay ports iOS's
  `RadarOverlay`/`RadarTileStore`: prefetch, only advancing to fully loaded
  frames, upscaling above RainViewer's zoom 7, a 30-second retry, pausing on
  HTTP 429, and the "Waiting for radar data" banner. The map credits
  OpenStreetMap and links RainViewer, as their terms require.
- **Core Location → `LocationManager`.** The Local Forecast page asks for
  *approximate* (coarse) location, and only when that page is first shown.
  It uses the platform `LocationManager`, so the app has no Google Play
  services dependency.
- **WidgetKit → Jetpack Glance.** One resizable home-screen widget: the
  small layout shows temperature, humidity and wind; the wider layout adds
  rain (24 h), pressure, UV and sunrise/sunset. WorkManager refreshes it
  every 15 minutes (iOS's widget timeline interval), and the app refreshes it
  after each dashboard refresh. The widget runs in the app's own process, so
  it reads the credentials directly, with no hand-over like iOS's shared
  keychain item. There are no lock-screen or watch complications (Android
  has no equivalent).
- **ESPProvision → `esp-idf-provisioning-android`.** Indicator pairing uses
  Espressif's official Android library, with the same protocol and payload
  as `IndicatorProvisioningClient.swift`: BLE scan for `PROV_` devices,
  Security 1 with the firmware's proof-of-possession, the SenseCAP
  credentials and language tag on the `sensecap-creds` endpoint first, then
  Wi-Fi. The Indicator firmware needs no change. Android 12+ asks for the
  "Nearby devices" permission (declared `neverForLocation`); Android 10–11
  need location permission for BLE scans instead.
  **Pairing with real hardware hasn't been tested yet**, because the
  emulator has no Bluetooth radio. The scan, permission and error screens
  have been checked on the emulator.
- **Tile Order** uses up/down arrows and a show/hide switch per tile, rather
  than drag-to-reorder. Arrows work with TalkBack and need no extra
  library.
- **Theme.** Material 3 with the iOS app's own AccentColor (#2A78D6, dark
  #3987E5). Wallpaper-based dynamic colour is deliberately off, so the app
  looks like the other platforms. Light/Dark/System come from Settings →
  Appearance.

## Rain Accumulation

The same rules as iOS (see [`ios/README.md`](../ios/README.md)'s "Rain
Accumulation tile" and "The Rain Accumulation chart"):

- **Tile and widget.** `SenseCAPClient.fetchLatestReadings()` replaces
  measurement `4213`'s raw since-reset value with
  `RainAccumulation.rollingTotal()` over the last 24 hours of history. It sums
  only the increases between readings, so a station reset can't read as
  negative rain. If that history request fails, the reading is left out
  rather than shown raw. The home-screen widget uses the same call.
- **Chart.** `HistoryChartSheet.kt` fetches the range plus a 24-hour lead-in
  (`TRAILING_WINDOW_SECONDS`), and `RainAccumulation.trailingTotals()` makes
  each point the rain in the 24 hours ending at it, so the newest point
  equals the tile.
- **"Total for period shown"** is `RainAccumulation.total()` over the raw
  readings inside the visible window, recomputed on every zoom and scroll.

## Where things are stored

All on the phone, in the app's private storage, removed when it's
uninstalled:

| What | Where |
|---|---|
| Device EUI | `shared_prefs/credentials.xml` |
| Application ID, API key | `shared_prefs/credentials.xml`, AES-GCM encrypted under the Keystore key `sensecap_credentials` |
| Theme, units, tile order, wind-rose range, setup-guide flag | `shared_prefs/settings.xml` |
| Records (daily summaries per device, up to 90 days) | `files/records/records-<EUI>.json` |
| Widget's last reading and the station position | `shared_prefs/widget.xml` |
| Radar map tiles (OpenStreetMap), cached by osmdroid | `cache/osmdroid/` (Android may clear it when space runs low) |

Settings → Change Device / Credentials clears the credentials and the
widget's cache and returns to onboarding.

Android backup is turned off (`android:allowBackup="false"`), which stops
cloud backups. On Android 12 and later it doesn't stop a device-to-device
transfer when setting up a new phone, so the app's files can be copied
across. That's harmless: the encrypted API ID and key can't be decrypted on
the new phone, because the Keystore key never leaves the phone it was made
on. The app finds it can't read them and goes back to onboarding, and the
user enters the credentials again.

## Translations

`res/values/strings.xml` holds the English. `values-fr`, `-de`, `-es`, `-it`,
`-nl`, `-pt-rBR` and `-pt-rPT` hold the translations, chosen from the system
language, with English as the fallback. `res/xml/locales_config.xml` also
lets you pick a language for just this app (Android 13+: Settings → Apps →
SenseCAP Weather → Language).

Android resources need names, so strings can't be keyed by their English
text as on the other platforms. Each name is derived from the English text,
and the default `values/` holds the English, so a missing translation still
shows English. Most translations were taken from the iOS String Catalog
(`ios/Localization/Localizable.xcstrings`) wherever the English text matches,
so the wording is the same on both. When adding a string, add it to
`values/strings.xml` and all seven `values-*/strings.xml`.
`TranslationsTest` fails if any locale is missing a key, has a stale one, or
changes a `%1$s`-style placeholder.

## Tests

```
cd android
./gradlew testDebugUnitTest              # JVM unit tests: models, formatting, networking (MockWebServer), radar, translations
./gradlew connectedDebugAndroidTest      # on a running emulator/phone: the Keystore credential store
```

The JVM suite mirrors the iOS `SenseCAP_WeatherTests`, using the same
reference values (USNO sun times, NWS charts, FAO-56 examples). Only
`CredentialsStoreTest` needs a device, because it exercises the real Android
Keystore. It uses its own preferences file, so it never touches the app's
saved credentials.

## GitHub releases

`scripts/release/build_release.sh` builds the release APK as
`SenseCAP-Weather-<version>-Android.apk`, alongside the Mac, Windows and
Indicator downloads. `versionName` in `app/build.gradle.kts` must match
`MARKETING_VERSION` in `macos/project.yml`, and `versionCode` must go up with
every release so phones accept the update. See
[`scripts/release/README.md`](../scripts/release/README.md).

## Third-party software

What the APK contains, besides the Android platform itself. The licence
texts are in `app/src/main/assets/licenses/` and on the in-app Third-Party
Licences page.

| Component | Used for | Author | Licence |
|---|---|---|---|
| [Android Jetpack](https://developer.android.com/jetpack) (AndroidX Core, Activity, Lifecycle, Glance, WorkManager) | App framework, home-screen widget, background refresh | The Android Open Source Project | Apache 2.0 |
| [Jetpack Compose](https://developer.android.com/compose) and Material 3 | The whole UI | The Android Open Source Project | Apache 2.0 |
| [Material Icons](https://fonts.google.com/icons) (`material-icons-extended`) | Tile, forecast and settings icons | Google | Apache 2.0 |
| [Kotlin](https://kotlinlang.org/) standard library, [kotlinx.coroutines](https://github.com/Kotlin/kotlinx.coroutines), [kotlinx.serialization](https://github.com/Kotlin/kotlinx.serialization) | Language runtime, async work, JSON | JetBrains and contributors | Apache 2.0 |
| [OkHttp](https://square.github.io/okhttp/) and [Okio](https://square.github.io/okio/) | Every HTTP request | Square, Inc. | Apache 2.0 |
| [osmdroid](https://github.com/osmdroid/osmdroid) | The Radar card's map | osmdroid contributors | Apache 2.0 |
| [esp-idf-provisioning-android](https://github.com/espressif/esp-idf-provisioning-android) | Indicator pairing over BLE | Espressif Systems | Apache 2.0 |
| [Protocol Buffers](https://github.com/protocolbuffers/protobuf) (`protobuf-javalite`) | The provisioning protocol's messages (via the ESP library) | Google | BSD 3-Clause |
| [Tink](https://github.com/tink-crypto/tink-java) (`tink-android`) | The provisioning session's encryption (via the ESP library) | Google | Apache 2.0 |
| [Gson](https://github.com/google/gson) | JSON inside the ESP library | Google | Apache 2.0 |
| [EventBus](https://github.com/greenrobot/EventBus) | The ESP library's connection events | greenrobot (Markus Junginger) | Apache 2.0 |
| JSR 305, Error Prone annotations, JSpecify, Guava `listenablefuture` | Annotations and one interface pulled in by the libraries above | Their respective authors | Apache 2.0 |

The ESP library also declares dependencies on Google ML Kit, Google Play
services, Firebase data-transport, CameraX and ZXing, which it uses only to
scan a pairing QR code. This app pairs by BLE scan instead, so
`app/build.gradle.kts` **excludes all of them**. That keeps closed-source
code and Google usage telemetry out of the APK, and cuts it from about 30 MB
to under 8 MB.

Test-only (not in the APK): [JUnit 4](https://junit.org/junit4/) (EPL 1.0),
[OkHttp MockWebServer](https://square.github.io/okhttp/) (Apache 2.0),
[org.json](https://github.com/stleary/JSON-java) (public domain; on the JVM,
where Android's own copy isn't available), and AndroidX Test (Apache 2.0).

Data and services the app shows, with the credit each requires:

| Service | Used for | Terms |
|---|---|---|
| [SenseCAP](https://sensecap.seeed.cc/) (Seeed Studio) | The station's readings, name and position | Your SenseCAP account |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | Radar map tiles | © OpenStreetMap contributors, ODbL. Credited on the map. Uses the standard tile server within its [usage policy](https://operations.osmfoundation.org/policies/tiles/) (osmdroid caches tiles and sends its own user agent) |
| [RainViewer](https://www.rainviewer.com/api.html) | Radar frames | Free API, attribution required. "Weather data by RainViewer" link under the map |
| [Open-Meteo](https://open-meteo.com/) | Forecast fallback and Air Quality | CC BY 4.0 data. Credited on the licences page |
| [U.S. National Weather Service](https://www.weather.gov/documentation/services-web-api) | Forecasts and alerts | Public domain |
