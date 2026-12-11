# SenseCAP Weather Station

A multi-platform application that pulls weather data from the [SenseCAP Portal](https://sensecap.seeed.cc/portal/) and displays it, using the [SenseCAP HTTP APIs](https://sensecap-docs.seeed.cc/introduction.html) (device data API: https://sensecap-docs.seeed.cc/device_data.html).

## Platforms

| Target | Status | Docs |
|---|---|---|
| Apache web server (macOS / Raspberry Pi) | Complete | [apache/README.md](apache/README.md) |
| iOS app (iPhone / iPad) | Complete | [ios/README.md](ios/README.md) |
| watchOS app (companion to the iOS app) | Complete | [ios/SenseCAP_Weather Watch App/README.md](ios/SenseCAP_Weather%20Watch%20App/README.md) |
| Standalone macOS app | Complete | [macos/README.md](macos/README.md) |
| Windows app | Complete | [windows/README.md](windows/README.md) |
| Android app | Complete; Indicator pairing not yet tested on hardware | [android/README.md](android/README.md) |
| SenseCAP Indicator firmware (companion touchscreen display) | Complete, verified on hardware | [indicator/README.md](indicator/README.md) |

Every platform shows the station's latest readings as tiles with 24-hour charts, plus station cards: Sun & Moon (sunrise, sunset, moonrise, moonset, phase), Derived values (heat index, wind chill, degree days, evapotranspiration), Records (kept locally, so they outlast SenseCAP's ~3-month history), a Wind Rose (24 hours, 7 days or 30 days; 24 hours only on the Indicator), and an animated RainViewer Radar map. The web page and the iOS, macOS, watchOS, Windows and Android apps also show any National Weather Service alerts (watches, warnings, advisories) in force at the station's location. The watch shows the compact cards, and the Indicator everything but radar. iOS, macOS and watchOS also have WidgetKit widgets and complications, and Android a home-screen widget.

Every platform is translated into French, German, Spanish, Italian, Dutch, and Brazilian and European Portuguese, following the device's language (the browser's, for the web pages; the paired iPhone's, for the Indicator) with English as the fallback. Each platform's README has a "Translations" section on how.

Each platform target above talks to SenseCAP directly (and, where it renders a forecast or air quality, to the National Weather Service / Open-Meteo directly too) — there's no shared server between them. watchOS and the SenseCAP Indicator are the exception: each is a companion rather than an independent target — watchOS built as an embedded target inside the iOS Xcode project and paired to it over WatchConnectivity, the Indicator a separate ESP32-S3 firmware paired to it over a BLE pairing flow the iOS app (or the Android app) initiates.

Every platform uses only its own operating system's frameworks (and, for the iOS app's Indicator pairing, Espressif's `ESPProvision`), except the Android app, which uses open-source third-party libraries: OkHttp, osmdroid, Espressif's `esp-idf-provisioning-android` and what they depend on. [android/README.md](android/README.md#third-party-software) lists each one with its licence, and the app shows them under Settings → About.

For setting the apps up and what they can do, see [USING.md](USING.md); for what happens to your data, see [PRIVACY.md](PRIVACY.md).

## Daemons

Separately from the user-facing platforms above, [`daemons/`](daemons/README.md) holds Ubuntu 26 Server background services with no UI: a poller that writes SenseCAP's latest reading to a well-known file, and publisher daemons that forward it to third-party weather aggregators — [Weather Underground](daemons/publishers/weather_underground/README.md), [CWOP](daemons/publishers/cwop/README.md), [PWSWeather](daemons/publishers/pwsweather/README.md), [Windy](daemons/publishers/windy/README.md), [Weathercloud](daemons/publishers/weathercloud/README.md), [OpenWeatherMap](daemons/publishers/openweathermap/README.md), and [AWEKAS](daemons/publishers/awekas/README.md) — an [MQTT publisher](daemons/publishers/mqtt/README.md) that puts the station into [Home Assistant](https://www.home-assistant.io) through MQTT discovery, plus a [notifier](daemons/notifier/README.md) that sends [ntfy](https://ntfy.sh) push alerts when the station stops reporting, goes offline, or runs low on battery, and (optionally) when the National Weather Service issues an alert for the station's location.

## Requirements

- Raw data is pulled from the SenseCAP portal via the SenseCAP HTTP APIs (the exceptions: each platform's forecast/air-quality display, which by necessity comes from the National Weather Service and Open-Meteo respectively, the NWS alert banners, from the National Weather Service, and the radar map, from RainViewer — the *location* they use, however, is itself pulled from SenseCAP).
- Data is displayed in JSON format.
- All HTTP APIs documented at https://sensecap-docs.seeed.cc/device_data.html are implemented.
- An application ID and API key are read from a config file — never hardcoded.

## Development

See [CLAUDE.md](CLAUDE.md) for commands (build/run/test) and architecture notes across the whole repo, and each platform's own README (linked above) for its full design.

## License

[MIT](LICENSE). The Android app bundles third-party libraries under their own licences (Apache 2.0 and BSD 3-Clause); see [android/README.md](android/README.md#third-party-software).
