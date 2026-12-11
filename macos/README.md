# macOS implementation

A native SwiftUI app for Mac (macOS 26.0+), ported from the iOS app in
`ios/` — the same tile dashboard and NWS forecast as
`apache/cgi-bin/current_weather.py`, plus a Local Forecast tab (sourced
from the Mac's own current location via Location Services, rather than the
SenseCAP station's position) that the web dashboard has no equivalent of —
see [`ios/README.md`](../ios/README.md)'s "Local forecast" — all in a
resizable window instead of a phone screen. Like the iOS app, it's its own
independent platform target:
it talks to the SenseCAP API directly, with no server in between (see the
root [CLAUDE.md](../CLAUDE.md)'s "Architecture").

No third-party dependencies — only Apple frameworks (SwiftUI, Charts,
Security, Foundation), matching this repo's no-third-party-packages
approach (the Android app is the one platform that deliberately uses
third-party libraries; see [android/README.md](../android/README.md)).

## Relationship to the iOS app

This isn't a from-scratch design — nearly every file here started as a copy
of its `ios/SenseCAP_Weather/` counterpart, the same "duplicate rather than
share" approach the iOS app itself took relative to the Apache/Python
backend (see the root CLAUDE.md). `Models/`, `Networking/`, and
`Formatting/` are **identical to iOS apart from three deliberate one-line
differences** (Foundation-only, no UIKit/AppKit dependency, so almost
nothing needed to change): `Networking/NWSClient.swift`'s `User-Agent`
string identifies this app as `-macOS/1.0` rather than `-iOS/1.0`, and
`Models/Credentials.swift`/`Models/Measurement.swift` each say "an Apple
platform"/"Apple platforms" where iOS's copy says "iOS" in a doc comment.
Nothing else in those three directories differs, and most of `Views/` is
close to identical too. The handful of real differences, all forced by APIs
that simply don't exist on macOS:

- **`HomeView`**: iOS uses a swipeable `TabView(.page)` — `PageTabViewStyle`
  doesn't exist on macOS (there's no swipe-between-screens gesture on a
  Mac). This app uses a plain `TabView`, which renders as a native top tab
  strip — the same pattern System Settings and many other Mac apps use for
  "a few top-level panes in one window." Three tabs either way: Dashboard,
  Forecast, and Local Forecast.
- **`Models/LocationProvider.swift`** (used by `LocalForecastView` — see
  [`ios/README.md`](../ios/README.md)'s "Local forecast"): byte-for-byte
  identical to iOS's copy, but the one file in `Models/` whose behavior
  actually differs per platform — `CLAuthorizationStatus.authorizedWhenInUse`
  doesn't exist on macOS (no foreground/background distinction the way
  there is on iOS), so a granted request lands on `.authorizedAlways`
  instead. Handled with a `#if os(macOS)` branch inside the one shared
  file rather than the two copies diverging.
- **`OnboardingView`**: no `.textInputAutocapitalization()` — that
  modifier doesn't exist on macOS (typing with a physical keyboard has no
  on-screen-keyboard shift state to control). Uses `.formStyle(.grouped)`
  for a more native-looking Mac form.
- **`DashboardView`/`HistoryChartView`/`ForecastCards.swift`**:
  `ToolbarItemPlacement.topBarTrailing` doesn't exist on macOS —
  `.primaryAction`/`.confirmationAction` are the cross-platform placements
  that land in the window toolbar's trailing area. `HistoryChartView` and
  `ForecastCards.swift`'s day-detail sheet (`DayHourlyForecastView`, shared
  by `ForecastView` and `LocalForecastView`) also drop
  `.navigationBarTitleDisplayMode` (iOS-only, no large-vs-inline title
  distinction in a sheet's title bar here) and `.presentationDetents` (no
  visual effect on a macOS sheet, which is a fixed-size modal window, not
  something that snaps to fractions of the screen) in favor of an explicit
  `.frame`.
- **App icon**: `SenseCAP_Weather/Assets.xcassets/AppIcon.appiconset/`
  holds the same artwork as the iOS app
  ([`ios/SenseCAP_Weather/Assets.xcassets/AppIcon.appiconset/`](../ios/SenseCAP_Weather/Assets.xcassets/AppIcon.appiconset)),
  just re-rasterized to the macOS `mac` idiom's ten slots (16/32/128/256/512
  pt at @1x and @2x) instead of iOS's single 1024×1024. `project.yml` sets
  `ASSETCATALOG_COMPILER_APPICON_NAME: AppIcon` (iOS's `project.yml` already
  did; macOS's didn't until the icon was added).

Everything else — the data models, the networking layer, the unit
conversions, the tile/badge/chart views, the theme picker, the Air Quality
tile and its location-sourcing story, the Rain Accumulation tile's rolling
24-hour total (and the trailing-24h rain chart behind it), the forecast
grids — is described in detail in
[`ios/README.md`](../ios/README.md) and applies here unchanged. This file
only covers what's different about running as a Mac app.

## Setup

1. Install [XcodeGen](https://github.com/yonaskolb/XcodeGen) if you don't
   have it (`brew install xcodegen`) — `project.yml` is the source of truth
   for the Xcode project; regenerate after editing it:
   ```
   cd macos && xcodegen generate
   ```
   `SenseCAP_Weather.xcodeproj` is checked in too, so you can also just open it
   directly in Xcode without installing XcodeGen, as long as you aren't
   changing project structure/settings.
2. Open `SenseCAP_Weather.xcodeproj` and run (⌘R) — no simulator/device
   destination to pick, it just runs on your Mac.
3. On first launch, the app shows the same welcome guide as iOS
   (`Views/SetupGuideView.swift`, reopened from the form's "How do I find
   these?" link), then prompts for your device's EUI, SenseCAP
   Application ID, and API Key (same credentials as
   `apache/config/config.ini`'s `[sensecap]` section, and the iOS app's
   onboarding — from the SenseCAP Portal: *Security → Access API keys*). It
   verifies them with a live request before saving, then never asks again.

Compile-check from the command line (no simulator destination needed, this
runs on the host Mac's own architecture):
```
xcodebuild -project macos/SenseCAP_Weather.xcodeproj -target SenseCAP_Weather -sdk macosx CODE_SIGNING_ALLOWED=NO build
```

## Where credentials live

Same as iOS: device EUI in `UserDefaults` (not a secret), Application
ID/API Key in the Keychain via `Models/KeychainStore.swift`. This app's
Keychain items are entirely separate from the iOS app's — even though both
happen to share the same bundle identifier (`org.davemercer.sensecapweather`,
intentional — see "Bundle identifier" below), they're different signed
binaries on different platforms, so the Mac app and a phone/simulator
install each hold onto (and prompt for) their own copy of your credentials
independently.

Use the toolbar menu (⋯) → "Change Device / Credentials" on the dashboard to
clear saved credentials and go through onboarding again.

## Bundle identifier

Deliberately the same as the iOS app's (`org.davemercer.sensecapweather`)
rather than a Mac-specific suffix — this is Apple's own recommended
approach for "the same app, offered on more than one of your platforms"
(as opposed to a Mac Catalyst build, which is a *literal* recompile of the
iOS target for macOS and would live inside `ios/`, not here). Since this
project has no App Store Connect record tying the two together, sharing an
identifier is cosmetic — mainly so a future look at either `project.yml`
makes it obvious they're the same app — but it costs nothing: they're
independently signed, independently built, and (per above) keep entirely
separate credentials.

## Window sizing

`SenseCAP_WeatherApp.swift` gives the root view `.frame(minWidth: 640,
minHeight: 560)` so the window can't be resized down to something the tile
grid can't lay out sensibly in, but otherwise leaves it freely resizable —
unlike a phone screen, there's no fixed viewport to design around, and the
tile grid's `.adaptive` columns (same `LazyVGrid` as iOS) just add more
columns per row as the window grows. `HistoryChartView`'s sheet gets its
own `.frame(minWidth: 480, minHeight: 420)` for the same reason iOS's
`.presentationDetents` doesn't carry over: a macOS sheet has no
built-in "medium/large" snapping to give it a sensible default size.

## Settings screen

Same `Views/SettingsView.swift` structure as iOS — see
[`ios/README.md`](../ios/README.md)'s "Settings screen" section for the
full story (the ellipsis toolbar button opens a sheet whose top-level page
is just **Appearance**/**Units** `NavigationLink`s plus the destructive
"Change Device / Credentials" action, each pushing its own dedicated page
rather than one crowded `Menu`). Only two iOS-only pieces don't carry over,
same reasoning as `HistoryChartView.swift`: no `.navigationBarTitleDisplayMode`
on macOS, and an explicit `.frame(minWidth:minHeight:)` in place of iOS's
`.presentationDetents` (a macOS sheet has no built-in size-snapping of its own).

## Tile order

Same Settings → **Tile Order** page and `Models/TileOrder.swift` as iOS —
see [`ios/README.md`](../ios/README.md)'s "Tile order" section. Rows are
dragged with the mouse (macOS `List` supports `.onMove` drags without edit
mode, so the iOS-only `.environment(\.editMode, ...)` line is left out).
Each row's show/hide switch and the hidden-tile list work as on iOS.
The saved order and hidden tiles are this Mac's own, separate from the
iPhone's.

## Trends, feels-like, and station warnings

Same as iOS: `Models/Trend.swift`, `Models/FeelsLike.swift`, and
`Models/StationStatus.swift` are identical copies, and so are the tile lines
and the orange warning banner. See [`ios/README.md`](../ios/README.md)'s
"Trends and feels-like" and "Station warnings" sections.

## NWS alerts

Same as iOS (see [`ios/README.md`](../ios/README.md)'s "NWS alerts"):
`Models/NWSAlert.swift` and `Views/NWSAlertViews.swift` are identical
copies, and `Networking/NWSAlertsClient.swift` differs only in its
User-Agent (`SenseCAP_WeatherApp-macOS`, like `NWSClient.swift`). Clicking
a banner opens the alert in a sheet, which `NWSAlertDetailView` gives a
minimum size on macOS, since a macOS sheet otherwise sizes to its content.

## Display theme

Same `AppTheme`/`@AppStorage("appTheme")`/`.id(theme)` mechanism as iOS
(see [`ios/README.md`](../ios/README.md)'s "Display theme" section for the
full story on why `.id(theme)` is there) — copied over as cheap insurance
against the same class of bug, even though this app's plain `TabView` has
no known equivalent of iOS's `TabView(.page)`/`UIPageViewController` issue
that made `.id(theme)` necessary there. `.navigationSubtitle` (used for the
device name under the dashboard's title) is native to macOS — it shows up
right in the window's own title bar as "SenseCAP Weather – \<device
name\>", no extra work needed.

## Unit preferences

Same mechanism as iOS — see [`ios/README.md`](../ios/README.md)'s "Unit
preferences" section for the full story. `Formatting/UnitPreferences.swift`,
`UnitConversion.swift`, `Models/Reading.swift`, `Models/Forecast.swift`
(including `ForecastUnitConversion`, used by the forecast cards too), and
`Networking/SenseCAPClient.swift` are byte-for-byte identical with iOS's
copies (as is every other file in those directories bar the three noted
under "Relationship to the iOS app" above); `Views/SettingsView.swift`
mirrors iOS's own (see "Settings screen" above) rather than
`DashboardView.swift` carrying the pickers itself. No `WatchConnectivityManager`
here to push preferences anywhere — macOS has no paired watch (see
[`SenseCAP_WeatherApp.swift`](SenseCAP_Weather/SenseCAP_WeatherApp.swift)'s own
doc comment).

## Station cards and widgets

The dashboard's station cards (Sun & Moon, Derived, Records, Wind Rose,
Radar) and the WidgetKit widget are the iOS app's, file for file — see
[ios/README.md](../ios/README.md)'s "Station cards" and "Widgets". The
differences:

- **Radar** wraps its `MKMapView` in an `NSViewRepresentable` instead of a
  `UIViewRepresentable`.
- **Records** are stored in this app's Application Support folder.
- **Widgets.** The `SenseCAP_Weather Widgets` extension (`project.yml`)
  compiles `../ios/Widgets/Shared` against this app's models and offers the
  small and medium sizes. A macOS widget extension must be sandboxed
  (`com.apple.security.app-sandbox` plus `network.client` for SenseCAP). The
  app's handover of credentials, units and position to the extension **can't
  use the keychain here**: on macOS, keychain sharing (access groups, or the
  data-protection keychain at all) needs a provisioning-profile-backed
  entitlement. Under this project's automatic signing, `SecItemAdd` fails
  with `errSecMissingEntitlement` (-34018). A Team-ID-prefixed App Group
  (`439DFSB44F.org.davemercer.sensecap-weather`) needs no profile on macOS, so
  `Models/WidgetConfig.swift` writes the config as `widget-config.json` in
  that group's container, with owner-only (0600) permissions. That's weaker
  than the keychain, because any process running as the same user can read
  the file, API key included. The app's own copy of the credentials stays in
  the keychain.

## Translations

Same languages and approach as the iOS app (see
[ios/README.md](../ios/README.md)'s "Translations"), following the Mac's
language setting: `macos/Localization/Localizable.xcstrings` and
`InfoPlist.xcstrings` hold the app's and widget's strings, a copy of the
iOS catalog plus the macOS-only "Dashboard" tab title. As with the shared
Swift files, keep the two catalogs in step when a string changes in both
apps.

## App Store and TestFlight

The Mac app has its own App Store Connect record, for bundle ID
`org.davemercer.sensecap-weather.mac` (its widget is `.mac.widgets`; the
iOS app uses `org.davemercer.sensecap-weather.ios`, so the two are separate
listings, not a universal purchase). The App Group the app and widget share
keeps its original name, `439DFSB44F.org.davemercer.sensecap-weather`: a
group's name doesn't have to match either bundle ID. See [ios/README.md](../ios/README.md)'s
"App Store and TestFlight" for the checklist both records need (privacy policy, App Privacy,
export compliance, review credentials, the "SenseCAP" name).

What's in place for the Mac:

- **App Sandbox.** Required on the Mac App Store. The app's entitlements
  (`project.yml`) turn it on, with outgoing network connections, Location
  Services (the Local forecast tab) and the App Group it shares with the
  widget, which was already sandboxed. Everything else it touches already
  lives in its container: UserDefaults, Application Support (the Records
  store), and its keychain items. A copy installed before the sandbox kept
  its settings, Records history and credentials outside the container, so
  the first sandboxed build starts fresh unless those are copied in (to
  `~/Library/Containers/org.davemercer.sensecap-weather.mac/Data/Library/`).
- **Privacy manifest.** `Privacy/PrivacyInfo.xcprivacy` (a copy of the iOS
  one) is built into the app and the widget.
- **Distribution signing.** `ExportOptions-AppStore.plist` exports for App
  Store Connect with automatic signing: the Apple Distribution certificate
  signs the app and the Mac Installer Distribution ("3rd Party Mac
  Developer Installer") certificate the `.pkg`. Both are in the keychain.

`bash scripts/testflight/upload_to_testflight.sh mac` archives and uploads
it to TestFlight (see [its README](../scripts/testflight/README.md)). To
make a build by hand (or Product → Archive, then Distribute App in Xcode):
```
xcodebuild -project macos/SenseCAP_Weather.xcodeproj -scheme SenseCAP_Weather \
  -configuration Release -destination 'generic/platform=macOS' \
  -archivePath build/SenseCAP_Weather-macOS.xcarchive archive
xcodebuild -exportArchive -archivePath build/SenseCAP_Weather-macOS.xcarchive \
  -exportOptionsPlist macos/ExportOptions-AppStore.plist \
  -exportPath build/AppStore-macOS -allowProvisioningUpdates
```
then upload the `.pkg` with Transporter. Raise `CURRENT_PROJECT_VERSION`
in `project.yml` for every upload. Mac screenshots are needed too: `scripts/app_store_screenshots/take_screenshots.sh mac`.

## GitHub releases

Outside the App Store, the app is released on GitHub as a notarized,
Developer ID–signed `.dmg`, built by `scripts/release/build_release.sh`
(see [its README](../scripts/release/README.md)). It's the same app,
exported with `ExportOptions-DeveloperID.plist` instead of the App Store
options. Notarization is why both targets set `ENABLE_HARDENED_RUNTIME`.

## Unit tests

`AstronomyTests`, `DerivedValuesTests`, `WindRoseTests` and
`RecordsStoreTests` are the iOS suite's. `WidgetConfigTests` differs: it
checks that the config file round-trips in the real App Group container with
0600 permissions.

`SenseCAP_WeatherTests/` mirrors `ios/SenseCAP_WeatherTests/` almost exactly —
same layout, same `MockURLProtocol`-backed networking tests — since the
underlying `Models`/`Networking`/`Formatting` code it exercises is itself
identical to iOS's bar three one-line differences (see "Relationship to the
iOS app" above).
There's no `WatchConnectivityManagerTests` here (macOS has no `Connectivity/`
directory — see [ios/README.md](../ios/README.md)'s "Apple Watch companion").

Run the suite:
```
xcodebuild -project macos/SenseCAP_Weather.xcodeproj -scheme SenseCAP_Weather -sdk macosx test
```
Don't pass `CODE_SIGNING_ALLOWED=NO` here — same Keychain reasoning as iOS's
equivalent command.
