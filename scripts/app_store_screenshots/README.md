# App Store screenshots

`take_screenshots.sh` takes the App Store screenshots for the iPhone, iPad,
Apple Watch and Mac apps, at sizes App Store Connect accepts, into
`screenshots/` at the repo root, which is checked in:

| Folder | Device | Size (pixels) | Shots |
|---|---|---|---|
| `iphone-6.9/` | iPhone 17 Pro Max simulator | 1320 × 2868 | dashboard, station cards, temperature chart, forecast, local forecast |
| `ipad-13/` | iPad Pro 13-inch (M5) simulator | 2064 × 2752 | the same five |
| `watch-44mm/` | Apple Watch Series 4 (44mm) simulator | 368 × 448 | dashboard, Derived, Sun & Moon |
| `mac/` | this Mac | 2880 × 1800 | dashboard, station cards, temperature chart, forecast |

```
bash scripts/app_store_screenshots/take_screenshots.sh            # all four
bash scripts/app_store_screenshots/take_screenshots.sh iphone mac # some
```

Each run also writes **captioned copies** to `screenshots/captioned/`,
at the same sizes, so either set can be uploaded to the same slots: the shot
shrunk onto a blue gradient under a one-line English headline. The captions
are in `caption.py` (`CAPTIONS`, and the shorter `WATCH_CAPTIONS`); edit them
there and rerun just the captioning, without retaking anything:

```
python3 scripts/app_store_screenshots/caption.py screenshots
```

The Mac captions are made from the bare window captures the script keeps
in `build/screenshot-mac-windows/` (gitignored: they're only an
intermediate step).

## How it works

Each app is built in Debug and launched with the environment variables of
`ScreenshotMode` (`ios/SenseCAP_Weather/Models/ScreenshotMode.swift`, copied
into the Mac and watch apps). They are ignored in Release, TestFlight and App
Store builds. They:

- hand the app credentials in memory, so a fresh simulator skips onboarding
  (the script reads them from the Mac app's widget config, or from
  `SCREENSHOT_EUI` / `SCREENSHOT_API_ID` / `SCREENSHOT_API_KEY` if set);
- **place the station in Seattle**, so the forecasts, weather alerts, air
  quality, Sun & Moon and radar show Seattle rather than where the station
  really is. The readings are still the station's own. Change `LATITUDE`,
  `LONGITUDE` and `STATION_NAME` at the top of the script to use another
  place;
- pick the page, scroll to the station cards, or open a chart, one shot
  each.

Units (°F, inHg, mph), US English and 12-hour times are passed as launch
arguments, so nothing is saved: not on the simulators, and not in the Mac
app's real settings. Screenshot runs also skip updating the widgets, so the
real Mac widget keeps your station's position. The simulators get a full
battery and signal status bar showing the current time, and are switched
to 12-hour time.

The Mac app is launched directly, its window resized to 1260 × 732 points
and captured, then centred on a blue gradient (`mac_canvas.py`), since the
Mac App Store only accepts exact 16:10 sizes. Your installed copy of the Mac
app is quit first (they share a bundle ID); reopen it afterwards. The window
capture needs Screen Recording permission for your terminal.

Data loads live, so each shot waits `LOAD_WAIT` seconds (12) after launch;
raise it on a slow connection if a shot shows a spinner.
