# Windows implementation

A native WPF app for Windows 10/11, ported from the macOS app in `macos/`
(itself ported from `ios/`) — the same tile dashboard, 24h/7d/30d history
chart, and NWS forecast as `apache/cgi-bin/current_weather.py`, plus a Local
Forecast tab (sourced from this PC's own location via
`Windows.Devices.Geolocation`, rather than the SenseCAP station's position)
matching iOS/macOS's own — see [`ios/README.md`](../ios/README.md)'s "Local
forecast". Like the other platform targets, it's its own **independent**
client: it talks to the SenseCAP/NWS/Open-Meteo APIs directly, with no
server in between (see the root [CLAUDE.md](../CLAUDE.md)'s "Architecture").

No third-party dependencies — .NET 8's own base class libraries
(`HttpClient`, `System.Text.Json`), WPF (part of the .NET Windows Desktop
runtime), and `Windows.Devices.Geolocation` (the WinRT projection of the
Windows SDK that ships with the .NET SDK itself) are all that's used. This
matches this repo's no-third-party-packages approach
(Android aside: see [android/README.md](../android/README.md)), with the
same one-exception shape the iOS app documents for `ESPProvision`: nothing
here needed an equivalent exception, since Windows' own frameworks already
covered everything (HTTP, JSON, geolocation, secret storage, a themeable
UI toolkit).

## Relationship to the macOS/iOS apps

Nearly every file here is a line-for-line C# translation of its
`macos/SenseCAP_Weather/` counterpart — same module boundaries
(`Models/`/`Formatting/`/`Networking/`/`Views/`), same types, same
conversion math, same measurement-ID tables, same request/response shapes.
The differences are all forced by things that simply don't exist on
Windows, or that WPF does differently from SwiftUI:

- **Icons**: SF Symbols don't exist on Windows. Rather than guess at
  Segoe Fluent Icons/MDL2 Assets' private-use-area codepoints (getting one
  wrong renders a blank box, and this port has no reliable reference for
  them), every icon is a standard Unicode emoji, rendered by Windows' own
  bundled Segoe UI Emoji font — see `Models/MeasurementInfo.cs`'s doc
  comment.
- **Keychain → Credential Manager**: `Models/CredentialManagerStore.cs`
  wraps the Win32 Credential Manager API (`advapi32.dll`'s
  CredWrite/CredRead/CredDelete) via P/Invoke — the closest Windows
  equivalent of Keychain Services, storing the API ID/key under the
  current Windows user's own credential store.
- **UserDefaults/`@AppStorage` → a small JSON settings file**:
  `Models/AppSettings.cs` persists the device EUI, display theme, and unit
  preferences to `%LOCALAPPDATA%\SenseCAP_Weather\settings.json`, and raises
  `INotifyPropertyChanged` on every change so every view bound to a
  property stays live — the same "every `@AppStorage` reader for one key
  stays in sync" behavior SwiftUI gives for free.
- **Core Location → `Windows.Devices.Geolocation`**:
  `Models/LocationProvider.cs` wraps `Geolocator`, requesting a single
  location fix per call (same one-shot-not-streaming design as the
  iOS/macOS `LocationProvider`). This is the one place this project's
  `.csproj` needs a Windows-SDK-versioned target framework
  (`net8.0-windows10.0.19041.0`) rather than a bare `net8.0-windows` — see
  the `.csproj`'s own comment.
- **SwiftUI Views → WPF Views**: each SwiftUI `View` struct became a WPF
  `UserControl` (for in-window content) or `Window` (for a "sheet" —
  History chart, Settings, a day's hourly breakdown — shown via
  `ShowDialog()`), with the fetch/refresh logic living directly in
  code-behind rather than a separate ViewModel layer — the same
  "the view owns its own async work" shape the SwiftUI code already had
  (`@State` + `.task`/`.refreshable` there; a plain `async`/`await` call
  from a `Loaded` handler, tracked with a `CancellationTokenSource`, here).
- **Swift Charts → a hand-drawn `Canvas`**: `Views/HistoryChartWindow.xaml.cs`
  draws the line+area chart itself (axis gridlines/labels, a straight-segment
  polyline and a translucent area fill, a mouse-move crosshair/tooltip)
  rather than depending on a charting library — no third-party dependency,
  matching this repo's framework-only approach everywhere else. The line
  is straight-segment rather than Catmull-Rom-smoothed, a deliberate
  simplification of Swift Charts' `.interpolationMethod(.catmullRom)`.
- **`.preferredColorScheme` → `Support/ThemeManager.cs`**: WPF has no
  built-in "follow this enum" theme abstraction. `ThemeManager` owns a
  fixed light/dark color palette (in code, not XAML — see its doc comment
  for why: WPF auto-freezes brushes loaded from a compiled XAML resource
  dictionary the moment they're consumed through a Style Setter, which
  broke an earlier version of this file that tried to mutate one shared
  brush's `Color` in place) and replaces the relevant `Brush.*` entries in
  `Application.Resources` on every theme change. Every `Window` sets its
  own `Background`/`TextElement.Foreground` directly (as an attribute on
  the `<Window>` tag) rather than through App.xaml's implicit
  `TargetType="Window"` style — the latter was observed to never actually
  repaint, even on first launch, for reasons that trace back to the same
  underlying WPF Style/Setter behavior.
- **Top tab strip, not a swipeable pager**: like macOS (see
  [`macos/README.md`](../macos/README.md)'s own note on this), there's no
  swipe-between-screens gesture on a desktop OS — `Views/HomeView.xaml`
  uses a `TabControl` restyled to look like a native segmented header bar
  (Dashboard/Forecast/Local Forecast), the same role macOS's plain
  (non-`.page`) `TabView` plays there.
- **App icon**: `Assets\app.ico` is the same artwork as the iOS/macOS app
  icon
  ([`ios/SenseCAP_Weather/Assets.xcassets/AppIcon.appiconset/`](../ios/SenseCAP_Weather/Assets.xcassets/AppIcon.appiconset)),
  packed into one multi-resolution `.ico` (16/32/48/64/128/256 px, each a
  PNG-compressed entry). The `.csproj`'s `<ApplicationIcon>` points at it,
  which sets both the `.exe`'s icon and — since no `Window` sets its own
  `Icon` — the default title-bar/taskbar icon for every window.

Everything else — the data models, the SenseCAP/NWS/Open-Meteo networking
layer, the unit conversions, the tile/badge/chart layout and behavior, the
Air Quality tile and its location-sourcing story, the Rain Accumulation
tile's rolling 24-hour total (`SenseCAPClient.FetchLatestReadingsAsync()`
replaces measurement `4213`'s raw since-last-reset value with one computed
via `Models/RainAccumulation.cs`'s `RollingTotal()`, the same delta-summing
approach as `ios`/`macos`) and the rain chart behind that tile (every point
is the rain that fell in the 24 hours ending at it, via the same file's
`TrailingTotals()`, fetched with a 24-hour lead-in beyond the charted range,
plus a "Total for period shown" row under Min/Max that follows the zoom, via
`Total()` — see [`ios/README.md`](../ios/README.md)'s "Rain Accumulation tile" and
"The Rain Accumulation chart" for the full reasoning on both), the forecast
grids — is
described in detail in [`ios/README.md`](../ios/README.md) and
[`macos/README.md`](../macos/README.md) and applies here unchanged. This
file only covers what's different about running as a Windows app.

## Setup

1. Install the [.NET 8 SDK](https://dotnet.microsoft.com/download/dotnet/8.0)
   (or newer — a newer SDK still targets `net8.0-windows10.0.19041.0` fine)
   if you don't have it.
2. Build and run:
   ```
   cd windows
   dotnet run --project SenseCAP_Weather
   ```
   Or open `SenseCAP_Weather.sln` in Visual Studio and press F5 — no project
   generation step needed (unlike the Xcode/XcodeGen platforms), since a
   plain `.csproj` is already the source of truth.
3. On first launch, the app prompts for your device's EUI, SenseCAP
   Application ID, and API Key (same credentials as
   `apache/config/config.ini`'s `[sensecap]` section, and the iOS/macOS
   apps' onboarding — from the SenseCAP Portal: *Security → Access API
   keys*). It verifies them with a live request before saving, then never
   asks again.

Compile-check from the command line:
```
dotnet build windows/SenseCAP_Weather/SenseCAP_Weather.csproj
```

## Where credentials live

Same split as iOS/macOS: device EUI in a small JSON settings file (not a
secret — see "Relationship to the macOS/iOS apps" above), Application
ID/API Key in Windows Credential Manager. Open Credential Manager
(`Control Panel → Credential Manager → Windows Credentials → Generic
Credentials`) and look for entries starting with
`SenseCAP_Weather.credentials:` to see them directly.

Use the dashboard's "⋯" menu → Settings → "Change Device / Credentials" to
clear saved credentials and go through onboarding again.

## Window sizing

`MainWindow.xaml` sets `MinWidth="760" MinHeight="600"` (and opens at
1040×780) so the window can't be resized down to something the tile grid
can't lay out sensibly in, but otherwise leaves it freely resizable — the
tile grid is a `WrapPanel`, so it just wraps more tiles per row as the
window grows, the same adaptive-column idea as iOS/macOS's `LazyVGrid`.
Each dialog (History chart, Settings, a day's hourly breakdown) gets its
own fixed-but-resizable size for the same reason iOS's
`.presentationDetents` doesn't carry over to a desktop dialog.

## Display theme

`Support/ThemeManager.cs` resolves `AppTheme.System` against Windows' own
"Choose your color" setting (read from the registry, the same value every
theme-aware Win32 app reads) and re-applies automatically both when the
user picks a different theme in Settings and when Windows' own system
theme changes live. See "Relationship to the macOS/iOS apps" above for why
this needed real engineering (rather than being a one-line port) — WPF's
`DynamicResource`/Style/Freezable interactions around live theme-switching
have more sharp edges than SwiftUI's `.preferredColorScheme`.

## Unit preferences

Same mechanism as iOS/macOS — see [`ios/README.md`](../ios/README.md)'s
"Unit preferences" section for the full story.
`Formatting/UnitConversion.cs`, `UnitPreferences.cs`, and
`Networking/SenseCAPClient.cs` carry the same conversion math and request
shapes as the iOS/macOS copies; `Views/SettingsWindow.xaml` holds the
Temperature/Pressure/Wind Speed pickers, mirroring
`ios/SenseCAP_Weather/Views/SettingsView.swift`'s own placement. No
WatchConnectivity-equivalent here — Windows has no paired companion device
for this app to push preferences to.

## Tile order

Settings → **Tile Order**: the dashboard's tiles in a list, with **Move Up**
/ **Move Down** buttons (a WPF `ListBox` has no built-in drag reordering) and
**Reset** for the default order. Each move is saved at once to
`settings.json` (`AppSettings.TileOrderStorage`, stored as `TileOrder`), and
the dashboard rearranges its existing tiles when Settings closes.
`Models/TileOrder.cs` is a line-for-line port of macOS's `TileOrder.swift` —
same stored form and ordering rules; see [`ios/README.md`](../ios/README.md)'s
"Tile order" section. **Hide** / **Show** switches the selected tile off or
on (in place of iOS/macOS's per-row switches). A hidden tile stays listed,
marked "(hidden)", and keeps its place. Hidden tiles are saved as
`HiddenTiles` in `settings.json` (`AppSettings.HiddenTilesStorage`), and
**Reset** also shows every tile again.

## Trends, feels-like, and station warnings

`Models/Trend.cs`, `Models/FeelsLike.cs`, and `Models/StationStatus.cs` are
line-for-line ports of the macOS models, with the same rules. They give the
same 3-hour trend line on the Temperature and Barometric Pressure tiles,
the same "Feels like" line, and the same orange banner for no new readings,
offline, or battery low. The banner is re-checked every minute by a
`DispatcherTimer`. See [`ios/README.md`](../ios/README.md)'s "Trends and
feels-like" and "Station warnings" sections.

## NWS alerts

National Weather Service alerts for the station's SenseCAP position appear
as banners under the station warnings, with the same rules, colours and
"couldn't check" note as iOS (see [`ios/README.md`](../ios/README.md)'s
"NWS alerts"). `Models/NWSAlert.cs` and `Networking/NWSAlertsClient.cs`
are ports of the Swift files. The banners and the detail window are built
in code in `Views/NWSAlertViews.cs`, like `StationCards.cs`. Clicking a
banner opens `NWSAlertWindow`, a dialog with the alert's full text.
`DashboardView.xaml.cs`'s `RefreshPositionDependentsAsync()` fetches the
station's position, then checks the alerts and the Air Quality tile
together.

## Station cards

Below the tiles, `Views/StationCards.cs` builds the same five cards as the
other apps (see [ios/README.md](../ios/README.md)'s "Station cards"). It
draws them in code rather than XAML, because each is a column of label/value
rows. The models are line-for-line C# ports: `Models/Astronomy.cs`,
`Models/DerivedValues.cs`, `Models/WindRose.cs` and `Models/RecordsStore.cs`.
The cards rebuild after each refresh and whenever a unit preference changes.
The Windows-specific parts:

- **Wind Rose** is a `WindRoseCard` control, kept across rebuilds like the
  radar, with a 24 Hours / 1 Week / 1 Month toggle (the chart window's
  `SegmentToggle` style). The pick is saved as `WindRoseRange` in
  `settings.json`. The longer ranges come from
  `SenseCAPClient.FetchWindRoseAsync` and are reused for 10 minutes, as on
  iOS.
- **Records** are kept in `%LOCALAPPDATA%\SenseCAP_Weather\records-<EUI>.json`,
  next to `settings.json`, with the same `SENSECAP_WEATHER_STORAGE_SCOPE`
  suffix. Each refresh backfills up to 3 missing days through
  `SenseCAPClient.FetchSeriesAsync`, and today's figures come from
  `DailySummary.Series`.
- **Radar.** WPF has no map control, and the app takes no third-party
  packages (so no WebView2 or Leaflet). `RadarCard` therefore draws its own
  fixed 3×2 grid of 256 px Web Mercator tiles at zoom 6, centred on the
  station: OpenStreetMap tiles underneath (requested with an identifying
  User-Agent, as OSM's tile policy asks) and one RainViewer layer per past
  frame on top at 70% opacity, cycled every 0.7 s. There's no pan or zoom.
  A frame joins the animation only once its layer has finished filling with
  at least one tile, so a half-drawn or failed frame is never shown. The frame
  list is reloaded every 10 minutes, because RainViewer drops frames older
  than about 2 hours; frames still listed keep their layers. The card credits
  both RainViewer and OpenStreetMap.

## Translations

Same languages as the Apple apps — French, German, Spanish, Italian,
Dutch, and Brazilian and European Portuguese — picked from Windows'
display language (`CultureInfo.CurrentUICulture`), with English as the
fallback and no in-app picker.

- `SenseCAP_Weather/Resources/Strings.resx` holds the English strings and
  `Strings.<culture>.resx` the translations (`fr`, `de`, `es`, `it`, `nl`,
  `pt-BR`, `pt-PT`); the SDK builds them into satellite assemblies.
  `Strings.pt.resx` is a copy of `pt-PT`, so any other Portuguese culture
  gets European Portuguese rather than English.
- Keys are the English text, with .NET `{0}` placeholders.
  `Support/Loc.cs`'s `Loc.T("Sunrise")` translates a string and
  `Loc.F("As of {0}", time)` a format string.
- **Keys that differ only in case.** A `.resx` can't hold two keys that
  differ only in case: the compiler keeps the first and drops the other,
  with warning MSB3568. So store each such text once.
  - When a lookup finds no exact match, `Loc.T` looks the key up again
    ignoring case. "24 Hours" therefore also serves "24 hours".
  - For all-caps text, `Loc.T` capitalizes the translation. XAML's
    all-caps headers ("TEMPERATURE") use the mixed-case key
    ("Temperature"); in French, for example, the header becomes
    "TEMPÉRATURE".
- XAML stays in English: each window and control calls
  `Loc.TranslateTree(this)` right after `InitializeComponent()`, which
  translates its titles, text, content, headers and tooltips, keeping any
  leading emoji or arrow. Text set later from code goes through
  `Loc.T`/`Loc.F`.
- To add a string, add the same key to `Strings.resx` and every
  `Strings.<culture>.resx` (and `Strings.pt.resx`).
- `SenseCAP_WeatherTests/AssemblyStorageScope.cs` pins the test run's UI
  culture to en-US, since the tests assert English text.
- Not translated: National Weather Service forecast and alert text. Dates
  and times follow the culture; other numbers keep a decimal point.

## GitHub releases

`scripts/release/build_release.sh windows` publishes the app (from this Mac
or any machine with the .NET 8 SDK) as a self-contained single-file
`SenseCAP Weather.exe`, so it runs without a .NET install, for `win-x64`
and `win-arm64`, and zips each one for a GitHub release. See
[its README](../scripts/release/README.md). The `.exe` isn't code-signed,
so SmartScreen warns on first run.

## Unit tests

`AstronomyTests`, `DerivedValuesTests`, `WindRoseTests`, `RecordsStoreTests`
(using a temp directory) and `RainViewerClientTests` mirror the Swift suites'
reference values.

`SenseCAP_WeatherTests/` mirrors `ios/SenseCAP_WeatherTests/`/
`macos/SenseCAP_WeatherTests/` closely — same layout, same
mock-HTTP-handler-backed networking tests (`Support/MockHttpMessageHandler.cs`
plays the role `MockURLProtocol.swift` does there). MSTest — the test
framework the .NET SDK ships project templates for — mirrors those other
platforms' own use of Apple's first-party XCTest, rather than a
third-party test package. `CredentialsStoreTests`/
`CredentialManagerStoreTests` exercise the *real* Windows Credential
Manager and a real on-disk settings file, clearing them before and after
each test, the same "against the real Keychain/UserDefaults" approach the
iOS/macOS suites use.

Those stores are scoped away from the real ones first, so a test run can
only ever destroy its own state. `Models/StorageScope.cs` reads a
`SENSECAP_WEATHER_STORAGE_SCOPE` environment variable and appends it to both
storage locations; `SenseCAP_WeatherTests/AssemblyStorageScope.cs` sets it to
`tests` from an `[AssemblyInitialize]`, which runs before the first access
to either store — necessary because both capture their location in a static
initializer. So the suite reads and writes
`%LOCALAPPDATA%\SenseCAP_Weather.tests\settings.json` and a
`SenseCAP_Weather.credentials.tests:` Credential Manager prefix, while the
real `%LOCALAPPDATA%\SenseCAP_Weather\settings.json` and
`SenseCAP_Weather.credentials:` entries are left untouched. Unset (every real
run of the app), the variable adds no suffix at all.

Run the suite:
```
dotnet test windows/SenseCAP_WeatherTests/SenseCAP_WeatherTests.csproj
```
