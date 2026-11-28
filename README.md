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
| SenseCAP Indicator firmware (companion touchscreen display) | Complete, verified on hardware | [indicator/README.md](indicator/README.md) |

Each platform target above talks to SenseCAP directly (and, where it renders a forecast or air quality, to the National Weather Service / Open-Meteo directly too) — there's no shared server between them. watchOS and the SenseCAP Indicator are the exception: each is a companion rather than an independent target — watchOS built as an embedded target inside the iOS Xcode project and paired to it over WatchConnectivity, the Indicator a separate ESP32-S3 firmware paired to it over a local-network pairing flow the iOS app initiates.

## Daemons

Separately from the user-facing platforms above, [`daemons/`](daemons/README.md) holds Ubuntu 26 Server background services with no UI: a poller that writes SenseCAP's latest reading to a well-known file, and publisher daemons that forward it to third-party weather aggregators — [Weather Underground](daemons/publishers/weather_underground/README.md), [CWOP](daemons/publishers/cwop/README.md), [PWSWeather](daemons/publishers/pwsweather/README.md), and [Windy](daemons/publishers/windy/README.md).

## Requirements

- Raw data is pulled from the SenseCAP portal via the SenseCAP HTTP APIs (the exceptions: each platform's forecast/air-quality display, which by necessity comes from the National Weather Service and Open-Meteo respectively — the *location* they use, however, is itself pulled from SenseCAP).
- Data is displayed in JSON format.
- All HTTP APIs documented at https://sensecap-docs.seeed.cc/device_data.html are implemented.
- An application ID and API key are read from a config file — never hardcoded.

## Development

See [CLAUDE.md](CLAUDE.md) for commands (build/run/test) and architecture notes across the whole repo, and each platform's own README (linked above) for its full design.

## License

[MIT](LICENSE)
