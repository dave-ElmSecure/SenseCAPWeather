# Privacy Policy

**SenseCAP Weather**
Effective date: December 11, 2026

SenseCAP Weather shows readings from your own SenseCAP weather station,
along with forecasts, weather alerts, air quality and radar. This policy
explains what information the apps handle, where it goes, and what stays on
your device.

**The short version:** we don't collect any information about you. There is
no account with us, no server of ours, no analytics, no advertising and no
tracking. The app talks directly to SenseCAP and to a small number of public
weather services to fetch weather data, and nothing it sends reaches us.

This policy covers the SenseCAP Weather apps for iPhone and iPad, Apple
Watch, Mac, Windows and Android, their widgets, and the SenseCAP Indicator
firmware.
The self-hosted components in this project (the web server pages and the
background services) are covered at the end.

## Information we collect

None. The developer of SenseCAP Weather does not receive, collect, store or
have access to any of your information, including your SenseCAP
credentials, your location or your station's readings.

## Information stored on your device

To work, the app keeps a few things on your own devices:

- **Your SenseCAP credentials:** your station's device EUI, and the
  Application ID and API key you created in the SenseCAP portal. On iPhone,
  iPad, Apple Watch and Mac they're stored in the system Keychain, on
  Windows in Windows Credential Manager, and on Android in the app's private
  storage, with the Application ID and API key encrypted by a key held in
  the Android Keystore that never leaves the phone. On the SenseCAP Indicator, they're
  stored in the device's own flash memory.
- **Your settings:** units, theme, and the order of the dashboard tiles.
- **Station records:** a daily summary of your station's highs, lows, rain
  and gusts, so the Records card can look back further than SenseCAP keeps
  history.
- **Recent weather data**, cached briefly so the app and widgets load
  quickly.

The iPhone app passes your credentials and settings to its own widgets and
to the Apple Watch app (over Apple's WatchConnectivity), and the Mac app
passes them to its widgets. The Android widget is part of the app itself,
so nothing is passed to it. The iPhone and Android apps also send your
Wi-Fi network name and password, your SenseCAP credentials and your
language to a SenseCAP Indicator, over an encrypted Bluetooth connection,
only when you choose to pair one. None of this leaves your devices for
anywhere else.

Deleting the app removes its settings, records and cached data (on
Android, its credentials too). Keychain
and Credential Manager items can outlive the app; to remove your
credentials, use the app's **Reset** button before deleting it, or delete
them in Keychain Access (Mac) or Credential Manager (Windows).

## Services the app connects to

The app fetches data directly from these services. Each receives only what
it needs to answer the request, along with your device's IP address, as
with any internet request. Their own privacy policies apply to what they
receive.

| Service | What it's used for | What it receives |
|---|---|---|
| [SenseCAP](https://sensecap.seeed.cc) (Seeed Studio) | Your station's readings, history and registered location | Your device EUI, Application ID and API key |
| [National Weather Service](https://www.weather.gov) (US) | Forecasts and weather alerts | A location: your station's, or yours for the Local forecast |
| [Open-Meteo](https://open-meteo.com) | Air quality, and forecasts outside the US | A location: your station's, or yours for the Local forecast |
| [RainViewer](https://www.rainviewer.com) | Radar images | The map area being shown |
| Map tiles: Apple Maps (iPhone, iPad, Mac) or [OpenStreetMap](https://www.openstreetmap.org) (Windows, Android, web) | The map behind the radar | The map area being shown (the Android app also sends its name and version as the user agent, as OpenStreetMap's tile policy asks) |

The locations sent to the National Weather Service and Open-Meteo are
coordinates only; no name, account or device identifier goes with them.

## Your location

The app asks for your location only for the **Local** forecast tab, which
shows the forecast where you are rather than where your station is. Your
location is used to make that one request to the National Weather Service or
Open-Meteo. It is not stored, not tracked in the background and not sent
anywhere else. If you don't grant permission, everything else in the app
still works.

On Android, the app asks only for your *approximate* location, and only
when you first open the Local forecast page.

On iPhone, the app also declares a camera permission because a component it
uses for SenseCAP Indicator pairing contains a QR-code scanner. The app
never uses the camera, and the permission prompt can never appear. The
Android app leaves that scanner (and the Google ML Kit, Play services and
Firebase components it would bring) out entirely, and has no camera
permission.

## Bluetooth

The iPhone and Android apps use Bluetooth only on the **Add SenseCAP
Indicator** screen, to find and pair an Indicator. On Android 12 and later
this is the "Nearby devices" permission, which the app declares it doesn't
use to work out your location. On Android 10 and 11, Android itself requires
location permission for any Bluetooth scan; the app uses it only for that
scan.

## Third-party code in the Android app

The Android app is built with open-source libraries (listed, with their
licences, under Settings → About → Third-Party Licences and in the
project's `android/README.md`). None of them is an analytics, advertising
or tracking library, and none sends anything anywhere except the requests
listed above.

## Self-hosted components

The project also includes web pages that run on your own web server, and
background services that run on your own Linux machine. You install and
configure these yourself, and they run under your control:

- The **web pages** read the SenseCAP credentials you put in their
  configuration file and contact the same services listed above. Radar
  pages also load the Leaflet map library from unpkg.com. They store a
  short-lived cache and your station's daily records on your server.
- The **publisher services** send your station's readings to the weather
  networks you choose to set up: Weather Underground, CWOP, PWSWeather,
  Windy, Weathercloud, OpenWeatherMap, AWEKAS, or your own MQTT broker. The
  **notifier** sends alerts through ntfy. Each one sends your station's
  readings, and the station ID, credentials and (where the network requires
  it) position you configured, only to the network it is for. Those
  networks' own privacy policies cover what they publish.

## Children

The app is not directed at children and collects no information from anyone,
including children.

## Changes to this policy

If this policy changes, the updated version will be published at the same
address, with a new effective date at the top.

## Contact

Questions about this policy: [dewmercer@gmail.com](mailto:dewmercer@gmail.com)
