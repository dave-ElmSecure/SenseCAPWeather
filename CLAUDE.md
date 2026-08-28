# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

The Apache implementation, the iOS app, the macOS app, the watchOS app, the Windows app, the SenseCAP Indicator firmware, the SenseCAP Poller daemon, the SenseCAP Weather Underground Publisher daemon, and the SenseCAP CWOP Publisher daemon (see below) are all feature-complete — [README.md](README.md)'s platform table is the summary view of the same thing. The Indicator firmware has been flashed to and verified on physical hardware (Wi-Fi, SenseCAP/Open-Meteo HTTPS fetches, the LVGL dashboard, and the 24h history chart all confirmed working) — see [indicator/README.md](indicator/README.md)'s "Status" and "Fixed after first hardware test" for what that surfaced. History charts show the last 24 hours only (no 7d/30d range picker — dropped after never working reliably on this device; see that README's "History is 24h only").

## Commands (Apache implementation)

All commands assume the repo root as cwd. No third-party packages are required — the CGI scripts use only the Python 3 standard library.

- Set up credentials (once): `cp apache/config/config.ini.example apache/config/config.ini` and fill in your SenseCAP API ID/key. This file is gitignored — never commit it.
- Syntax-check the CGI scripts: `python3 -m py_compile apache/cgi-bin/*.py`
- Run a single endpoint directly (no Apache needed) by setting `QUERY_STRING` and executing it as a script — CGI scripts read params from that env var and write an HTTP-style response (status/header lines, then JSON) to stdout:
  ```
  QUERY_STRING="device_eui=2CF7F1C0XXXXXXXX" python3 apache/cgi-bin/view_latest_telemetry_data.py
  ```
- Run the unit tests (stdlib `unittest`, no third-party test packages): `python3 -m unittest discover -s apache/tests -v`
- Full local Apache setup/reload steps (macOS httpd vs Raspberry Pi apache2) are in [apache/README.md](apache/README.md).

## Commands (iOS implementation)

No third-party dependencies (Apple frameworks only, no CocoaPods/SPM packages) — **with one deliberate, documented exception**: Espressif's `ESPProvision` SDK, added as a Swift Package (`ios/project.yml`'s `packages:` block), used only by `Networking/IndicatorProvisioningClient.swift` to pair with a SenseCAP Indicator over BLE (Espressif's own `wifi_provisioning`/protocomm protocol, used by the Indicator firmware — see `indicator/main/net/provisioning.c`). Hand-rolling that protocol's session-security handshake in Swift was considered and rejected in favor of Espressif's own official client.

- Regenerate the Xcode project after editing `ios/project.yml` (requires `brew install xcodegen` once): `cd ios && xcodegen generate` — this project now also defines the embedded watchOS companion target (see "Commands (watchOS implementation)" below), so this is the one `xcodegen generate` for both.
- Compile-check from the command line: `xcodebuild -project ios/WeatherStation.xcodeproj -scheme WeatherStation -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build`. Use `-destination`, not a plain `-sdk` override — since the `WeatherStation` target now embeds a watchOS dependency, a bare `-sdk` forces both targets to resolve into the same platform's build directory and fails with a "Multiple commands produce ... WeatherStation.app" error. Use `-scheme WeatherStation`, not `-target WeatherStation`: since the `ESPProvision` Swift Package was added, a `-target` build fails compiling `ESPProvision` itself with "unable to resolve module dependency: 'SwiftProtobuf'" (its own transitive package dependency) — only a scheme build resolves and orders the full package graph correctly. Confirmed reproducible: `-target` fails this way even right after a clean `-resolvePackageDependencies`, while `-scheme` against the identical project succeeds.
- Run the `WeatherStationTests` unit test target (XCTest, no third-party test packages): `xcodebuild -project ios/WeatherStation.xcodeproj -scheme WeatherStation -destination 'platform=iOS Simulator,name=iPhone 17' test`. Omit `CODE_SIGNING_ALLOWED=NO` here — an unsigned test bundle can't read/write the Keychain, which `KeychainStoreTests`/`CredentialsStoreTests` need; Simulator automatic signing needs no paid account.
- Full setup/architecture notes are in [ios/README.md](ios/README.md).

## Commands (macOS implementation)

Also no third-party dependencies. A native port of the iOS app (see below) — most commands mirror it exactly, just with `macos/` in place of `ios/` and no simulator/device destination to pick (it just builds for the host Mac):

- Regenerate the Xcode project after editing `macos/project.yml`: `cd macos && xcodegen generate`
- Compile-check from the command line: `xcodebuild -project macos/WeatherStation.xcodeproj -target WeatherStation -sdk macosx CODE_SIGNING_ALLOWED=NO build`
- Run the `WeatherStationTests` unit test target: `xcodebuild -project macos/WeatherStation.xcodeproj -scheme WeatherStation -sdk macosx test` (also omit `CODE_SIGNING_ALLOWED=NO`, same Keychain reasoning as iOS above).
- Full setup/architecture notes, and what's different from iOS, are in [macos/README.md](macos/README.md).

## Commands (watchOS implementation)

Also no third-party dependencies. Complements (doesn't replace) the iOS app — and unlike macOS, it isn't a separate Xcode project: its code lives in `watchos/`, but it's built as an **embedded target inside `ios/WeatherStation.xcodeproj`** (`ios/project.yml` defines both targets — see [watchos/README.md](watchos/README.md)'s "Embedded target" — so that installing the iOS app on a device also installs the paired watch app automatically, the way Apple's own watch-app template works). There's no `watchos/project.yml`/`.xcodeproj`.

- Regenerate the Xcode project after editing `ios/project.yml` (which now includes the `WeatherStation Watch App` target): `cd ios && xcodegen generate` — same command as the iOS section above, since it's the same project.
- Compile-check the watch target from the command line: `xcodebuild -project ios/WeatherStation.xcodeproj -target "WeatherStation Watch App" -destination 'generic/platform=watchOS' CODE_SIGNING_ALLOWED=NO build`. Use `-destination` here, not a plain `-sdk` override — an explicit `-sdk` on a target with cross-platform dependencies forces *every* target in the graph (including this one) to resolve into the same platform's build directory, which fails with "Multiple commands produce ... WeatherStation.app", and separately makes the watch target's asset catalog require a watchOS Simulator runtime installed locally just to compile a device build. `-destination` avoids both problems.
- Compile-check the iOS target (which pulls in the watch target as an embedded dependency): `xcodebuild -project ios/WeatherStation.xcodeproj -target WeatherStation -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build` (same `-destination`-not-`-sdk` reasoning as above).
- Run the `WeatherStation Watch AppTests` unit test target: `xcodebuild -project ios/WeatherStation.xcodeproj -scheme "WeatherStation Watch App" -destination 'platform=watchOS Simulator,name=Apple Watch Series 9 (45mm),OS=10.5' test` (any installed watchOS Simulator satisfying the 10.0 deployment target works; adjust the device/OS to what's installed locally). `SenseCAPClient.fetchDeviceInfo()`'s one POST call is tested via its extracted `parseDeviceInfo(from:deviceEUI:)` rather than end-to-end — see `watchos/WeatherStationTests/Support/MockURLProtocol.swift`'s doc comment for why (the watchOS Simulator's URL loading system doesn't route POST-with-body requests through a custom `URLProtocol`, unlike iOS/macOS).
- Full architecture notes, what's different from iOS, and the WatchConnectivity pairing story are in [watchos/README.md](watchos/README.md).

## Commands (Windows implementation)

No third-party dependencies — .NET 8's own base class libraries, WPF, and `Windows.Devices.Geolocation` (the WinRT projection of the Windows SDK that ships with the .NET SDK itself) cover everything, the same no-exception shape as macOS/watchOS.

- Build/run: `cd windows && dotnet run --project WeatherStation` (or open `WeatherStation.sln` in Visual Studio and press F5) — a plain `.csproj` is already the source of truth, no XcodeGen-equivalent project-generation step.
- Compile-check from the command line: `dotnet build windows/WeatherStation/WeatherStation.csproj`
- Run the `WeatherStationTests` unit test target (MSTest, no third-party test packages): `dotnet test windows/WeatherStationTests/WeatherStationTests.csproj`. `CredentialsStoreTests`/`CredentialManagerStoreTests` exercise the real Windows Credential Manager and a real settings file, clearing them before/after each test — the same "against the real Keychain/UserDefaults" approach the iOS/macOS suites use. `WeatherStationTests/AssemblyStorageScope.cs` sets `SENSECAPWEATHER_STORAGE_SCOPE=tests` before any test runs, which moves both stores aside (`%LOCALAPPDATA%\SenseCAPWeather.tests\settings.json`, and a `WeatherStation.credentials.tests:` Credential Manager prefix), so a test run can only destroy its own scope and never the real SenseCAP credentials saved on the machine.
- Full setup/architecture notes, and what's different from macOS/iOS, are in [windows/README.md](windows/README.md).

## Commands (Indicator implementation)

Firmware for the SenseCAP Indicator hardware (ESP32-S3 + RP2040 touchscreen display), living in `indicator/`. Unlike the other platform targets, it depends on an external prerequisite that isn't part of this repo: Seeed's own `SenseCAP_Indicator_ESP32` reference firmware repo, cloned as a sibling directory, for its board-support code (display/touch/RP2040-link bring-up) — see [indicator/README.md](indicator/README.md)'s "Toolchain" for why that isn't vendored in here instead.

- One-time setup: install ESP-IDF (verified against v5.3.5) and clone the board-support prerequisite alongside this repo: `cd .. && git clone https://github.com/Seeed-Solution/SenseCAP_Indicator_ESP32.git` (or point `SENSECAP_INDICATOR_BSP_DIR` at wherever you keep it).
- Configure + build (from a shell with ESP-IDF's `export.sh` sourced): `cd indicator && idf.py set-target esp32s3 && idf.py build`.
- Flash + monitor over USB: `idf.py -p <PORT> flash monitor`.
- Full layout, verified build notes, scope, and the credential-provisioning design (an iOS-side "Add SenseCAP Indicator" pairing flow, not on-device text entry) are in [indicator/README.md](indicator/README.md).

## Commands (daemons implementation)

Also no third-party dependencies. A separate, host-level component from the three platform targets above — Ubuntu 26 Server background services (not user-facing apps), living in `daemons/`, that poll SenseCAP and push to third-party weather aggregators. The poller (`daemons/poller/`), the Weather Underground publisher (`daemons/publishers/weather_underground/`), and the CWOP publisher (`daemons/publishers/cwop/`); see [daemons/README.md](daemons/README.md) for all three, any further planned daemons, and the shared code (`daemons/include/`) they use.

- Syntax-check: `python3 -m py_compile daemons/include/src/*.py daemons/poller/src/*.py daemons/publishers/weather_underground/src/*.py daemons/publishers/cwop/src/*.py`
- Run the unit tests (stdlib `unittest`, one invocation per daemon since each has its own `tests/` dir):
  ```
  python3 -m unittest discover -s daemons/include/tests -v
  python3 -m unittest discover -s daemons/poller/tests -v
  python3 -m unittest discover -s daemons/publishers/weather_underground/tests -v
  python3 -m unittest discover -s daemons/publishers/cwop/tests -v
  ```
- Run the poller in the foreground without installing, against a config file of your choice: `SENSECAP_POLLER_CONFIG=/path/to/poller.ini SENSECAP_POLLER_LOG_DIR=/tmp/log python3 daemons/poller/src/poller.py` — add `--once` to poll a single time and exit rather than looping. `SENSECAP_POLLER_LOG_DIR` is required for any non-root/non-installed run: the default (`/var/log/sensecap-weather`) is only writable once `install.sh` has created and `chown`ed it as root.
- Run the Weather Underground publisher the same way, against the poller's output file: `SENSECAP_WU_PUBLISHER_CONFIG=/path/to/wu_publisher.ini SENSECAP_WU_PUBLISHER_LOG_DIR=/tmp/log python3 daemons/publishers/weather_underground/src/publisher.py` — also takes `--once`. It watches the fixed path `/var/tmp/SenseCAP.data` (not configurable — see [daemons/publishers/weather_underground/README.md](daemons/publishers/weather_underground/README.md)'s "What it watches"), so a local run needs the poller (or a hand-written file of that shape) writing there.
- Run the CWOP publisher the same way: `SENSECAP_CWOP_PUBLISHER_CONFIG=/path/to/cwop_publisher.ini SENSECAP_CWOP_PUBLISHER_LOG_DIR=/tmp/log python3 daemons/publishers/cwop/src/publisher.py` — also takes `--once`, plus `--calc-passcode CALLSIGN` to print an amateur-radio callsign's APRS-IS passcode and exit. It watches the same fixed `/var/tmp/SenseCAP.data` path as the WU publisher, but — unlike it — publishes over a raw APRS-IS TCP connection instead of HTTP (see [daemons/publishers/cwop/README.md](daemons/publishers/cwop/README.md)'s "Publishing protocol"), and needs the station's position in its own config (`latitude`/`longitude`) since APRS reports carry position inline rather than looking it up server-side the way Weather Underground does.
- Install any of the three as a systemd service on Ubuntu 26 Server (creates an unprivileged `sensecap` account shared by all of them, deploys to `/opt/sensecap-weather`, prompts for credentials/interval): `sudo bash daemons/poller/installer/install.sh` / `sudo bash daemons/publishers/weather_underground/installer/install.sh` / `sudo bash daemons/publishers/cwop/installer/install.sh`. Reverse with the matching `uninstall.sh` in each daemon's `installer/` — each only removes its own files, only tearing down the shared account/directories once no sibling daemon is left installed.
- Full layout, config format, output data file format, and scheduling rules are in [daemons/poller/README.md](daemons/poller/README.md); each publisher's unit-conversion table and data-file-watching rules are in [daemons/publishers/weather_underground/README.md](daemons/publishers/weather_underground/README.md) and [daemons/publishers/cwop/README.md](daemons/publishers/cwop/README.md) respectively.

## Project purpose

A multi-platform application that pulls weather data from the SenseCap Portal (https://sensecap.seeed.cc/portal/) and displays it, using the SenseCAP HTTP APIs documented at https://sensecap-docs.seeed.cc/introduction.html (device data API: https://sensecap-docs.seeed.cc/device_data.html).

## Architecture

Five user-facing platform targets, each an **independent** client of SenseCAP (and, where relevant, NWS/Open-Meteo) with no shared server or process between them — implementation order below doesn't imply a runtime dependency:

1. **Apache Web Server** (macOS and Raspberry Pi), in `apache/` — each SenseCAP Device Data API endpoint is a standalone Python 3 CGI script run by `mod_cgi`, no long-running app process. Two endpoints (`current_weather.py`/`current_weather_txt.py`) aren't passthroughs: they render the latest telemetry as human-readable HTML, pulling in an NWS forecast and an Open-Meteo air-quality tile using the station's own registered SenseCAP position for both. `view_latest_telemetry_data` (and the two HTML pages, which reuse it) is cached for 5 minutes keyed off the reading's own timestamp, since SenseCAP only refreshes that data on its own ~5-minute cadence; time-ranged/history endpoints are intentionally left uncached. Full design (caching internals, module layout, endpoint table): [apache/README.md](apache/README.md).
2. **iOS app** (iPhone/iPad, `ios/`) and **macOS app** (`macos/`) — SwiftUI, Apple frameworks only, no server in between. macOS is a file-by-file port of iOS rather than an independent design: `Models/`, `Networking/`, `Formatting/` are identical apart from three deliberate one-line differences (`NWSClient.swift`'s `User-Agent` string, and a platform name in two doc comments — `Credentials.swift`, `Measurement.swift`), and `Views/` differs only where an API doesn't exist on macOS. Both intentionally duplicate (rather than share/call into) the Apache backend's logic — labels/units/icons, unit conversions, the Air Quality tile's SenseCAP-position sourcing, the NWS forecast grids. Full designs: [ios/README.md](ios/README.md), [macos/README.md](macos/README.md).
3. **watchOS app** (`watchos/`) — a satellite of the iOS app rather than a fully independent target. Built as an **embedded target inside `ios/WeatherStation.xcodeproj`** (no `watchos/project.yml`/`.xcodeproj` of its own), so installing the iOS app also installs the watch app. It has no onboarding UI: the already-onboarded iOS app pushes SenseCAP credentials to it over WatchConnectivity on first pairing; once paired, it talks to SenseCAP/Open-Meteo directly like the others. It's also a reduced scope — one screen, no history charts, no NWS forecast screen. Full design: [watchos/README.md](watchos/README.md).
4. **Windows app** (`windows/`) — WPF (.NET 8), a from-scratch-but-line-for-line port of the macOS app's `Models`/`Networking`/`Formatting` modules, with the same duplicate-the-logic pattern (no shared code, no server) as every other target. Icons, secret storage, settings persistence, and location services each swap in the closest Windows framework equivalent (emoji instead of SF Symbols, Windows Credential Manager instead of Keychain, a small JSON file instead of UserDefaults, `Windows.Devices.Geolocation` instead of Core Location) — see [windows/README.md](windows/README.md)'s "Relationship to the macOS/iOS apps" for the full list and the WPF-specific theming quirks it needed to work around.
5. **SenseCAP Indicator firmware** (`indicator/`) — an ESP-IDF/C/LVGL port of the iOS Dashboard onto Seeed's SenseCAP Indicator hardware (ESP32-S3 + RP2040 touchscreen display), same reduced-scope-satellite relationship to iOS that watchOS has: no onboarding UI of its own, credentials arrive via a local-network pairing flow the iOS app initiates (iOS discovers the Indicator over mDNS and pushes its saved credentials to it — see [indicator/README.md](indicator/README.md)'s "Credential provisioning" for why this needed new iOS-side code too, in `ios/WeatherStation/Networking/IndicatorProvisioningClient.swift`/`Views/AddIndicatorView.swift`). Depends on an external prerequisite outside this repo (Seeed's own board-support firmware, cloned as a sibling directory — see that README's "Toolchain"). Verified end-to-end on physical hardware.

Separately from those platform targets, `daemons/` holds Ubuntu 26 Server background services with no UI of their own: the SenseCAP Poller polls SenseCAP on a schedule and writes the latest reading to a well-known file (`/var/tmp/SenseCAP.data`), and two publisher daemons watch that file and forward it to third-party weather aggregators — the Weather Underground Publisher via the PWS Upload Protocol, and the CWOP Publisher to the Citizen Weather Observer Program over APRS-IS — a producer/consumer split via a shared file on one host, not a client of any of the three platform targets above. Further weather-aggregator pusher daemons, if any, would follow the same pattern alongside them under `daemons/publishers/`. Full design: [daemons/README.md](daemons/README.md). Each of `daemons/`, `daemons/include/`, `daemons/poller/`, `daemons/publishers/weather_underground/`, and `daemons/publishers/cwop/` also has its own `REQUIREMENTS.md` alongside its `README.md`, spelling out binding constraints (logging format/rotation/retention, installer behavior, etc.) that changes to that daemon need to keep satisfying.

## Requirements driving the design

- Raw data is pulled from the SenseCAP portal via the SenseCAP HTTP APIs (the exceptions: `current_weather.py`'s forecast section and Air Quality tile, and their iOS/macOS/watchOS/Windows equivalents, which by necessity come from the National Weather Service and Open-Meteo respectively; the *location* they use, however, is itself pulled from SenseCAP). A narrower, still-SenseCAP-only exception: the Rain Accumulation measurement (`4213`) — a running total since the station was last reset, not scoped to any window — is shown everywhere as a *computed* rolling 24-hour total derived from SenseCAP's own recent history for that measurement (summing only the non-negative increase between consecutive readings, so a mid-window station reset can't be read as negative rainfall), not the single raw since-reset value SenseCAP itself reports for it; see `apache/README.md`'s "Rain Accumulation" section and the equivalent section in each native app's README (`ios/`, `macos/`, `watchos/`, `windows/`) for the platform-specific mechanics. `view_latest_telemetry_data.py`/`list_telemetry_data.py` are unaffected — they remain byte-for-byte SenseCAP passthroughs; this only changes what the human-readable pages/app UIs display.
- Data is displayed in JSON format.
- All HTTP APIs documented at https://sensecap-docs.seeed.cc/device_data.html are to be implemented.
- An application ID and API key are read from a config file (do not hardcode credentials).
