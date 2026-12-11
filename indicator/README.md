# Indicator implementation

A SenseCAP Indicator port of the iOS app's Dashboard: one reading per
swipeable full-screen page, tap/swipe for a smoothed history chart,
5-minute auto-refresh. Firmware for the
[SenseCAP Indicator](https://wiki.seeedstudio.com/Sensor/SenseCAP/SenseCAP_Indicator/Get_started_with_SenseCAP_Indicator/)
— dual MCU (ESP32-S3 running this app and, per bsp's own board
descriptor, also driving the LCD directly over its RGB-parallel
interface — not proxied through the RP2040 the way this doc originally
assumed; see `main/board/display_init.h`), 3.95" 480×480 capacitive
touchscreen, Wi-Fi + BLE, no battery
(USB-C powered only — a plugged-in wall/desk display, not a portable
device). Like iOS/macOS/watchOS, it's an **independent** client of
SenseCAP/Open-Meteo — no shared server, no code sharing with the other
targets, same duplicate-the-logic pattern already used across this repo
(see root [CLAUDE.md](../CLAUDE.md)'s "Architecture").

**Status:** flashed to and verified on a physical Indicator — Wi-Fi
connects, the device fetches real SenseCAP readings and Open-Meteo Air
Quality data over HTTPS, the LVGL dashboard renders them, the screen is
stable with no rendering artifacts, touch taps/swipes land accurately in
the correct direction, tapping a tile's visible content opens its history
chart, the chart (fixed to the last 24 hours — see "History is 24h only"
below) plots real data, and BLE pairing with the iOS app (see "Credential
provisioning" below) works end to end — a fresh, unprovisioned Indicator
paired with a real iPhone joins the given Wi-Fi network and boots
straight into the dashboard:
```
I app_main: Wi-Fi connected, got IP: 192.168.4.44
I app_main: dashboard started (position on file: yes)
I app_main: refresh: updated 10 tile(s) + air quality
I history_chart: chart: 96 point(s) plotted, raw value range [18.40, 27.30]
```

Getting there surfaced a long string of real hardware-only bugs no
amount of `idf.py build` could have caught — see "Fixed after first
hardware test" below for the full list (boot ordering, LVGL
thread-safety, a stack overflow, an RGB-panel rendering mode, a PSRAM
clock silently falling back 3x slower than intended, a Wi-Fi-stack
init-ordering crash, a mirrored touch axis on both X and Y, a missing NTP
time sync, undersized response buffers, those buffers' own fix starving
mbedTLS from scarce internal DRAM, and an iOS-side mDNS resolution
issue). Each is the kind of thing that only shows up once real hardware,
real HTTPS/TLS traffic, and real concurrent tasks are actually running.
Real Wi-Fi/SenseCAP credential provisioning (BLE pairing plus an
on-screen manual-entry fallback — see "Credential provisioning" below)
replaced what used to be this section's one deliberate stub (a
Kconfig-baked SSID/password, described in earlier revisions of this
file).

**Added later, fully hardware-verified:** the four onboard
CO2/TVOC/temperature/humidity sensor tiles (see "Onboard sensor tiles"
below) — added after this "verified on a physical Indicator" status was
already established. Flashed to this same physical unit
(`idf.py -p /dev/cu.usbserial-1110 flash`, port identified by its
`1A86:7523` CH340-style USB-UART bridge VID:PID, distinct from the
RP2040's own separate native-USB port) and observed booting clean across
several independent power-on resets, no crash/panic on any of them, with
the rest of the dashboard (real SenseCAP fetch, Air Quality, history
cache, NTP) all continuing to work exactly as before. Onboard CO2 and
TVOC (from this device's built-in sensor) worked from the very first
test; temperature/humidity (from a separate external probe this device
takes a cable input from) initially never arrived — extensive
investigation (a 6-minute full-packet capture, and a direct I2C probe of
this board's alternate onboard temperature source, both described in
detail in "Onboard sensor tiles" below) pointed to the probe being
absent, but the real cause turned out to be simpler: the external
probe's cable was plugged into the wrong port. Once corrected, all four
readings arrived immediately, with no code changes needed — this app's
temperature/humidity handling had been correct the whole time, exactly
as structurally identical to its already-working CO2/TVOC handling as
expected:
```
I onboard_sensor: onboard sensor UART link started (port 2, GPIO 19/20)
I onboard_sensor: first indoor temperature reading received: 22.5 C
I onboard_sensor: first indoor humidity reading received: 55.8 %RH
I onboard_sensor: first TVOC reading received: index 0.0
I onboard_sensor: first CO2 reading received: 1045.0 ppm
```
All four readings are plausible, real, live sensor values (CO2 in
particular has been observed to vary meaningfully across different
test sessions — 852 / 697 / 609 / 1045 ppm — confirming genuinely live
data, not a stuck or hardcoded value); TVOC in particular is worth a
note: it reliably starts at exactly 0.0 right after a fresh probe
connection and climbs steadily over the following few minutes (observed
ramping 0 → 1 → 3 → 10 → 25 → 45 → 60 over about 5 minutes in one
extended test), which matches Sensirion's documented VOC Index
baseline-calibration behavior exactly rather than indicating a decode
bug. Confirming the four onboard-sensor tiles actually render correctly
on the physical screen (every test here only watched the serial log
over USB, never the display itself) is left as follow-up — see "Onboard
sensor tiles" below and "Next steps" at the bottom of this file.

**Added later still: local 24h history + tap-to-chart for the four
onboard tiles.** Requested directly, once the tiles themselves were
already working: "maintain a local 24 hour history of measurements
taken at 5 min intervals and present the graph when the appropriate
tile is tapped just like the other tiles in the application." Flashed
to the same physical unit and confirmed over real elapsed wall-clock
time, not just a clean build:
```
I onboard_sensor_history: sampled onboard sensor history (co2=1 tvoc=1 temp=1 humidity=1 point(s) so far)
I app_main: dashboard started (position on file: yes)
...5 minutes later, no reset, no code involved beyond the running app itself...
I onboard_sensor_history: sampled onboard sensor history (co2=2 tvoc=2 temp=2 humidity=2 point(s) so far)
```
The second line's count incrementing from 1 to 2 for all four readings,
five real minutes after the first, is the meaningful confirmation here
— it proves the periodic sampling genuinely works over time on the real
5-minute timer, not just once at boot. A temporary diagnostic (removed
before this was considered done) also confirmed the *read* side
directly — `onboard_sensor_history_get("indoor_co2", ...)`, the same
call a real tile tap makes, correctly returned the sampled point back
out. Not verified: the full 288-point/24h rollover (would need 24 real
hours to reach naturally — reviewed carefully in code instead, see
"Onboard sensor tiles" below), and what the resulting chart actually
looks like on the physical screen (still only ever observed via the
serial log, same caveat as the paragraph above).

**Added later still: a configurable screen timeout.** Requested
directly: "Add a setting that allows me to set the screen timeout to
one of: 10s,30s,1min,10min,off." Confirmed on physical hardware with a
temporary diagnostic exercising the real apply-then-persist call pair a
Settings tap makes: default loaded as 10s with nothing saved, a changed
value took effect within the same boot (the idle screen visibly waited
for the new timeout instead of the old one — not just "the call didn't
error"), and reflashing the identical build (a reboot, no code change)
correctly reloaded the persisted value from NVS rather than falling
back to the default, confirming the setting survives a power cycle.
Diagnostic removed before the final flash — see "Inactivity screen"
below's "Screen timeout is configurable" for the full design and
verification detail. Not verified: what the new Screen Timeout row
looks like on the physical Settings screen — same "serial log only,
never the display" caveat as everything else added this session.

## Toolchain

ESP-IDF v5.3.5 + LVGL 8.3 (matching the vendored LVGL copy in the
`SenseCAP_Indicator_ESP32` repo referenced below). `main/idf_component.yml`
pins `idf: ">=5.1"` open-ended rather than the top-level
[SenseCAP_Indicator_ESP32](https://github.com/Seeed-Solution/SenseCAP_Indicator_ESP32)
repo's own README-stated "use v5.1.x, not any lower or higher" — that
warning is stale even for their own code (their `examples/indicator_basis`
builds clean under v5.3.5 too, which is what this project actually
verified against).

**Why not the newer v6.0.2 (also installed locally)?** Tried it directly
rather than guessing — it gets further than you'd expect (cJSON moved
out of ESP-IDF core and into the Component Registry between v5.3.5 and
v6.0.2 — `espressif/cjson` would need adding), but it fails at compile
time: the vendored `iot_button` component's `button_adc.c` includes
`driver/gpio.h` via a transitive include path that v5.x's looser
component-dependency resolution tolerated but v6.x's stricter
`component_validation.cmake` now rejects outright ("esp_driver_gpio
component(s) is not in the requirements list of iot_button"). Also,
`wifi_provisioning` — this project's real BLE Wi-Fi/SenseCAP credential
provisioning depends on it, see "Credential provisioning" below — no
longer exists as a core component at all under v6.0.2, likely
moved/renamed the same way mdns/cjson were (mdns itself is no longer a
dependency of this project at all — see idf_component.yml — now that
credential provisioning is BLE-based rather than mDNS-based), so moving
to v6.x would need that dependency re-researched too. Both are bugs/gaps
in Seeed's own `SenseCAP_Indicator_ESP32`
repo (which this project deliberately doesn't fork/patch — see below),
not something fixable here; worth retrying once that repo catches up to
newer ESP-IDF, or if you're willing to patch a local fork of it.

This project does **not** vendor a copy of Seeed's board-support code
(display panel driver, touch driver, IO-expander/RP2040 reset sequencing,
onboard LoRa radio and barometric sensor bring-up — the `bsp` component
and its own dependencies, `bus`/`i2c_devices`/`iot_button`/`lora`/
`radio_drivers`/`smtc_ral`/`liblorahub`, roughly 2.5MB across ~130 files).
Instead it references that repo directly via `CMakeLists.txt`'s
`EXTRA_COMPONENT_DIRS`. **Before building, clone it as a sibling of this
repo:**
```
cd .. && git clone https://github.com/Seeed-Solution/SenseCAP_Indicator_ESP32.git
```
(or set `SENSECAP_INDICATOR_BSP_DIR` to wherever you keep it, if not a
sibling directory). Then, with ESP-IDF's `export.sh` sourced:
```
idf.py set-target esp32s3
idf.py build
idf.py -p <PORT> flash monitor
```

`sdkconfig.defaults`' flash/PSRAM/partition settings are copied from that
repo's `examples/indicator_basis/sdkconfig.defaults` (proven working on
this exact hardware) with one correction verified by actually building:
`CONFIG_ESPTOOLPY_FLASHFREQ_80M`, not `_120M` — the nominal `_120M=y` flag
in their checked-in defaults doesn't match the effective 80MHz value in
their own already-built `sdkconfig` (this board's flash chip is Quad, not
Octal/OPI, so it can't run at the same 120MHz their Octal PSRAM does; see
the comment in `sdkconfig.defaults` for the exact build error this
avoids). `CMakeLists.txt` also disables warnings-as-errors project-wide
(`add_compile_options(-w)`), matching `indicator_basis`'s own
`CMakeLists.txt` — needed because the vendored `bus` component has a
pre-existing format-string warning that ESP-IDF's default `-Werror=all`
turns fatal, not something this project's own code can fix.

**Release downloads.** `scripts/release/build_release.sh indicator` builds
the firmware from scratch (with an `sdkconfig` generated from
`sdkconfig.defaults`, not your local one) into two GitHub release files:
`SenseCAP-Weather-<version>-Indicator-full.bin` for a first install
(flashed at `0x0`, which also blanks NVS and so the device's Wi-Fi
settings, credentials and records) and `-Indicator-app.bin` for updates
(flashed at `0x10000`, which keeps them). See
[its README](../scripts/release/README.md).

## Scope for v1

In:
- One tile per measurement the device actually reports, plus the Air
  Quality tile — same data-driven set as iOS (`Measurement.swift`'s `all`/
  `priority`), not a hardcoded fixed list.
- Four more tiles, always present regardless of what SenseCAP itself
  reports, for the Indicator's own onboard CO2/TVOC/temperature/humidity
  sensor package — see "Onboard sensor tiles" below. This reverses this
  section's own earlier "Out" note (see below) that these were a
  "distinct, unrelated feature this app has no reason to touch" —
  requested directly afterward: "Integrate the Seeed Studio CO2/TVOC
  sensor that ships with the SenseCAP Indicator and have it display CO2
  and the TVOC as well as anything else it can measure in their own
  tiles."
- 5-minute auto-refresh, matching SenseCAP's own update cadence (same
  reasoning as `DashboardView.swift`'s `autoRefreshTimer`). Each refresh
  also re-fetches every tile's 24h history into a background cache (see
  "History is fetched continuously, not on tap" below) — history charts
  never trigger a network fetch of their own.
- Tap a tile for its history chart (last 24 hours only — no range
  picker; see "History is 24h only" below), mirroring
  `HistoryChartView.swift` minus its Catmull-Rom smoothing curve and its
  7d/30d range options. A Y-axis scale (5 labels, real min-to-max value
  span, unit included) is shown to the left of the chart; no X-axis
  (time) scale is shown.
- On-device Settings page (gear icon, top-right of the dashboard —
  `ui/settings_screen.c`) covering Appearance (Light/Dark — see
  "Light/Dark appearance" below), per-user display units for
  Temperature/Pressure/Wind Speed (`format/unit_preferences.h`), applied
  to both tiles and history chart Y-axis labels, and the inactivity
  screen's own timeout (10s/30s/1min/10min/Off — see "Inactivity screen"
  below's "Screen timeout is configurable") — the on-device counterpart
  to iOS's Settings/Appearance/Units screens (plus one setting with no
  iOS counterpart), flattened onto one screen since this device's small
  option counts don't need iOS's drill-down navigation.
- A date/time label floats over the dashboard's top-left corner (24-hour
  time, no seconds; mm/dd/yy date, in the station's own local timezone —
  see "Date/time display" below), and the system clock resyncs over NTP
  every hour, not just once at boot.
- After 10 seconds with no touch anywhere in the app, an inactivity
  screen (`ui/idle_screen.c`) takes over showing only a large time, a
  smaller date below it, and a large current Temperature reading —
  the next touch anywhere restores whatever was showing before (the
  dashboard, a history chart, or Settings). See "Inactivity screen"
  below.

Out (can follow later, each as its own separate pass):
- Onboarding UI, forecast screens, local (device-position) forecast —
  watchOS already sets the precedent for a deliberately reduced-scope
  companion; Indicator is at least that reduced to start.
- The Indicator's own onboard LoRaWAN radio — still out of scope; this
  app otherwise only consumes SenseCAP/Open-Meteo over Wi-Fi plus (as of
  the CO2/TVOC/temperature/humidity tiles above) the onboard sensor
  package, and has no reason to also touch LoRaWAN specifically.

## Screen design

`ui/dashboard_tileview.c` shows a 3x3 grid of tiles per screen (LVGL's
grid layout, one page of an `lv_tileview`), swiping left/right between
pages of 9 — closer to iOS's own scrollable tile grid than this app's
original one-tile-per-full-screen design (each page there held exactly
one reading; see the "Fixed after first hardware test" bug list below
for one real gotcha that design change surfaced: a page can no longer
have "the" single tap target once it holds 9 tiles, so the per-page
click handler was replaced with a per-card one only). Tapping any tile
opens that tile's chart page (`ui/history_chart.c`). `ui/tile.c`'s fonts
(Montserrat 14 for the title, 24 for the value) are sized for a roughly
150x150px grid cell, not a full screen.

## Onboard sensor tiles

Four more tiles — "Indoor CO2", "Indoor TVOC", "Indoor Temperature",
"Indoor Humidity" — always appended after the SenseCAP-driven tiles and
the Air Quality tile, sourced from this device's own onboard
CO2/TVOC/temperature/humidity sensor package rather than from a
SenseCAP/Open-Meteo fetch. This reverses an earlier scope decision (see
"Scope for v1" above): requested directly, "Integrate the Seeed Studio
CO2/TVOC sensor that ships with the SenseCAP Indicator and have it
display CO2 and the TVOC as well as anything else it can measure in
their own tiles."

**Hardware topology.** This board is dual-MCU (see `board/display_init.h`'s
doc comment on the display side of that same fact): the ESP32-S3 this
app runs on has no direct connection to the onboard sensor chips at all
— they're wired to the RP2040 co-processor instead, which polls them
itself and streams readings to the ESP32-S3 as small packets over a
plain UART link (GPIO 19/20, 115200 8N1, fixed wiring — not
configurable). Confirmed from Seeed's own reference firmware
(`SenseCAP_Indicator_ESP32`'s `examples/indicator_basis/main/model/
indicator_sensor.c`, read directly as a reference for this feature —
see below), which also confirms the actual chips: a Sensirion SCD41 (CO2
+ its own temperature/humidity) and a TVOC sensor, both built into the
Indicator unit itself, plus a Sensirion SHT41 for a second, dedicated
ambient temperature/humidity reading — physically a *separate* probe
accessory that plugs into an external port on the device via cable,
confirmed on real hardware (see "Status" at the top of this file):
initial testing showed only CO2/TVOC packets ever arriving, which turned
out to be because that external probe was plugged into the wrong port,
not a firmware or protocol issue — once correctly connected,
temperature/humidity packets started arriving immediately with no code
changes. All three chips speak the identical RP2040 packet protocol
regardless of which are built-in vs. plugged in externally, so this
module treats them uniformly; only the physical connection differs.
Each UART packet is one byte of packet-type tag followed by a
little-endian `float` payload, framed with Consistent Overhead Byte
Stuffing (COBS) so a `0x00` byte can serve as an unambiguous frame
delimiter on the wire.

**Where the protocol code came from.** `main/sensor/cobs.c/.h` and the
protocol constants in `main/sensor/onboard_sensor.c` were read from that
same reference firmware file (`indicator_sensor.c`'s `PKT_TYPE_*` enum
and `esp32_rp2040_comm_task()`) rather than reverse-engineered from wire
captures — the RP2040 side is Seeed's own unmodified firmware, so this
app's ESP32-S3 side needs to speak the exact protocol it already expects,
byte-for-byte. `cobs.c/.h` itself is carried over essentially unchanged
(only doc comments were rewritten to this project's own style; the
algorithm is untouched, already proven correct against this exact
RP2040 firmware) rather than vendored via the `bsp` component reference
this project otherwise uses for board support (see "Toolchain" above) —
that reference repo's own examples each vendor their own private copy of
this same small, self-contained utility rather than sharing it as a bsp
component, so this project follows that same pattern instead of adding
it to `CMakeLists.txt`'s `EXTRA_COMPONENT_DIRS`.

**Only 4 of the 6 available readings are surfaced.** The RP2040 protocol
also reports the SCD41's own temperature/humidity (`PKT_TYPE_SENSOR_
SCD41_TEMP`/`_HUMIDITY`), which this app's `sensor/onboard_sensor.c`
receives but deliberately discards rather than adding two more tiles for.
That chip's own temperature/humidity readings run measurably warmer than
ambient due to self-heating during CO2 sampling — Seeed's own reference
firmware makes the identical choice (its `SENSOR_DATA_TEMP`/
`SENSOR_DATA_HUMIDITY` types are wired only to the SHT41's packets, never
the SCD41's), which is strong independent confirmation this is the right
reading to surface, not just this app's own guess.

**Tile labeling.** Every onboard tile's title starts with "Indoor " —
`ui/tile.h`'s `onboard_sensor_kind_t` — specifically to stay visually
distinct from a same-named SenseCAP cloud reading: a real station can
report its own "CO2" channel (measurement_id `"4100"`, see
`format/measurement.c`'s `kKnownMeasurements`), which is a completely
different sensor at a completely different physical location from this
device's own onboard one. Without that prefix, a user with such a
station could see two tiles both just labeled "CO2" with no way to tell
which is which.

**History chart, backed by a local 24h rolling sample — not
`net/history_cache.h`.** Tapping an onboard-sensor tile opens its
history chart exactly like every other tile (`ui/dashboard_tileview.c`'s
`rebuild_tiles()` attaches the same `tile_card_click_cb` to these four
cards as everything else). Requested directly, after the tiles
themselves already existed: "maintain a local 24 hour history of
measurements taken at 5 min intervals and present the graph when the
appropriate tile is tapped just like the other tiles in the
application." These readings never go through `net/history_cache.h` —
there's no server to fetch a 24h history from (they arrive continuously
over UART, not from a periodically-polled HTTP endpoint) — so a new,
purpose-built module, `sensor/onboard_sensor_history.c/.h`, owns this
instead: a PSRAM-backed rolling series per reading (288 points — 24h at
a 5-minute sample interval, `ONBOARD_HISTORY_MAX_POINTS`), sampled from
`onboard_sensor_get()`'s live snapshot on the same 5-minute timer that
already drives the SenseCAP tiles' own refresh (`app_main.c`'s
`refresh_timer_cb()` — a deliberate choice to share one existing clock
rather than add a second independent timer for a cadence this feature
explicitly asked for, even though the sampling itself involves no
network I/O and has nothing functionally to do with that other
refresh's fetch). Once a series reaches capacity, appending a new point
evicts the oldest — a true rolling window, via a plain shift-then-append
(`onboard_sensor_history.c`'s `append_point()`) rather than a circular
buffer: an O(288) `memmove()` sounds worse than it is, given this only
runs once every 5 minutes, and it keeps the stored points always
simple, contiguous, and already-chronological for the reader — the same
"simplicity over micro-optimization" choice this app already makes
elsewhere (e.g. `ui/dashboard_tileview.c`'s insertion sort).
`ui/history_chart.c` routes a tap on one of these four tiles to
`onboard_sensor_history_get()` instead of `history_cache_get()` (by
`measurement_id` — the four `"indoor_..."` sentinels — see
`onboard_chart_info_for()`, which also supplies the chart's title and
Y-axis fallback unit, since `measurement_info_for()` only knows real
SenseCAP ids); everything else about the chart screen (the 0-1000
internal normalization, the 5-label Y-axis scale, no X-axis) is
unchanged, shared code.

Confirmed on real hardware (see "Status" at the top of this file): the
initial seed sample recorded one point for all four readings
immediately, and — critically, since this needed real elapsed wall-clock
time to prove, not just a clean build — the next scheduled 5-minute
refresh cycle correctly grew every series to two points, confirming the
periodic append actually works over time, not just once at boot. Not
verified: the full 288-point rollover (would take 24 real hours to reach
naturally — reviewed carefully in code instead, not exercised live), and
what the chart screen actually looks like on the physical display (every
verification here read the serial log over USB; nobody has tapped a
physical onboard-sensor tile and looked at the resulting chart yet).

**Refresh cadence — two different ones, deliberately.** The four
onboard tiles' *displayed value* is updated in place
(`ui/dashboard_tileview.c`'s `onboard_sensor_refresh_cb()`) every 3
seconds — deliberately independent of, and far more frequent than, the
5-minute SenseCAP/Open-Meteo refresh cycle the rest of the dashboard
runs on, since this device's own sensor data isn't rate-limited by a
cloud API the way SenseCAP's "latest telemetry" is. This is a cheap
label-text rewrite (no LVGL object creation/deletion, no network I/O),
so a short interval costs nothing; it roughly matches the onboard
SCD41's own real-world sampling cadence, so polling faster wouldn't
actually surface newer data most of the time anyway. Before the RP2040
has sent a given reading's first packet since boot (briefly, right after
power-on), that tile shows an em dash placeholder rather than a
misleading "0". The *history chart* behind each tile samples on a
separate, much coarser cadence — every 5 minutes, matching what was
explicitly requested (see "History chart, backed by a local 24h rolling
sample" above) — so the tile you're looking at can visibly tick over
several times between one history point and the next; that's expected,
not a bug, the same way a SenseCAP tile's own displayed value doesn't
change between its own 5-minute history samples either.

**A real bug found (and fixed) along the way, unrelated to hardware.**
Adding this feature's own sentinel measurement_ids (`"indoor_co2"`,
`"indoor_tvoc"`, `"indoor_temp"`, `"indoor_humidity"`) meant enlarging
`net/sensecap_client.h`'s `SENSECAP_MEASUREMENT_ID_MAX` (previously 8
bytes — enough for a 4-digit SenseCAP id, but not for these longer
strings). That constant turned out to already be one byte too small for
the *existing* `"air_quality"` sentinel (11 characters + NUL = 12) once
its own terminating NUL was counted: `ui/tile.c` and
`net/history_cache.c` both silently truncated it to `"air_qua"` when
copying it into a `tile_data_t`/`history_cache_entry_t` buffer. That
truncation happened to be self-consistent between those two files (both
truncate to the same 7 characters, so a cache lookup keyed off a tile's
own truncated id still matched), but `ui/history_chart.c` compares an
incoming measurement_id against its own separately-declared
`AIR_QUALITY_ID = "air_quality"` string *literal* — never truncated,
since it's just a pointer, not copied into a fixed buffer — so
`strcmp("air_qua", "air_quality")` never matched. Net effect: tapping
the Air Quality tile's chart showed the right plotted data and Y-axis
units (both of those paths went through the self-consistently-truncated
comparison), but the wrong title (`measurement_info_for()`'s generic
"Measurement air_qua" fallback instead of "Air Quality"). Fixed by
enlarging `SENSECAP_MEASUREMENT_ID_MAX` to 20 — comfortably fits
`"air_quality"` and all four `"indoor_..."` sentinels with room to
spare. Found via source reading while sizing this feature's own
constants, not as an observed on-screen symptom — this app's earlier
"verified on hardware" pass (see "Status" at the top of this file)
evidently never happened to tap the Air Quality tile specifically while
watching for a mislabeled title.

**Build-verified and hardware-verified.** This feature was written by
reading Seeed's reference firmware source directly, then confirmed to
build clean against ESP-IDF v5.3.5 (see "Toolchain" above), with zero
warnings under `-Wall -Wextra` on every touched/added file (checked
directly against the compiler, bypassing this project's own
`CMakeLists.txt`, which suppresses warnings project-wide). It has since
also been flashed to and run on the physical Indicator this whole
project was originally verified against — see "Status" at the top of
this file for the captured serial log and what it confirms: real UART
traffic, decoded by this app's own `cobs.c`/`onboard_sensor.c`, produced
correct, live-varying readings for all four onboard measurements — CO2,
TVOC, indoor temperature, and indoor humidity — with the rest of the
dashboard (real SenseCAP fetch, Air Quality, history cache, NTP)
continuing to work with this feature running alongside it, no crash, no
panic, across every test. Along the way, an initial round of testing
found only CO2/TVOC packets arriving, prompting real investigative work
(a 6-minute full-packet-log capture, and a direct I2C probe of this
board's alternate onboard temperature source — both still described in
detail above, since the methodology remains useful even though the
underlying assumption it was testing turned out to be wrong) before the
actual cause surfaced: the external temperature/humidity probe was
plugged into the wrong port on the physical device, not a firmware
issue. Once corrected, all four readings arrived immediately with no
code changes — this app's SHT41-handling code, structurally identical
to its CO2/TVOC handling the whole time, had simply never been tested
against a properly-connected probe until then. `PKT_TYPE_CMD_POWER_ON`
being sufficient to start the stream, and the framing assumptions in
`rp2040_comm_task()`'s doc comment, are both confirmed true in practice
against real traffic from all three sensor chips, not just read from
source. What's still unconfirmed: nobody has yet looked at the physical
screen to confirm the four tiles actually render — only the serial log,
watched over USB, was observed. Every other subsystem in this README
earned its "verified" status the hard way (see "Fixed after first
hardware test" below, a list of exactly the kind of bug a clean build
cannot catch) — this one has too, now.

## Credential provisioning

> **Android too.** The Android app (`android/`) pairs an Indicator with exactly
> the same protocol and payload as the iOS flow described below — Espressif's
> `esp-idf-provisioning-android` library, Security 1 with the same
> proof-of-possession, the `sensecap-creds` endpoint first, then Wi-Fi — so the
> firmware needs nothing extra for it. See
> `android/app/src/main/java/org/davemercer/sensecapweather/indicator/IndicatorProvisioningClient.kt`.
> Android-side pairing hasn't yet been tested against real hardware.

The device needs five secrets/settings to get running from a completely
fresh state: Wi-Fi SSID, Wi-Fi password, device EUI, SenseCAP Application
ID, and API Key — none of which it has any way to obtain on its own.
Requested directly as "a way to configure the indicator to get WiFi
creds, EUI, etc onto the device," with three candidate mechanisms to
choose from. One was ruled out before implementation: reading a config
file from an SD card. This exact board variant
(`SENSECAP_INDICATOR_D1`, per Seeed's own board descriptor in the
`SenseCAP_Indicator_ESP32` bsp component) has `FUNC_SDMMC_EN=(0)` and
`FUNC_SDSPI_EN=(0)`, with every SD-related GPIO pin defined as
`GPIO_NUM_NC` — a hardware fact for this variant, not a driver gap, so
there's no SD card slot to read from. The other two are both
implemented, and the device presents a choice screen between them on
first boot (`ui/provisioning_choice_screen.c`) whenever it isn't already
fully provisioned (`net/provisioning.c`'s `provisioning_is_complete()` —
true only once the ESP-IDF Wi-Fi driver's own NVS-backed station
credentials AND this app's own SenseCAP credentials
(`storage/credentials_store.c`) are both present):

1. **Pairing to an iPhone, over BLE.** Built on ESP-IDF's own
   `wifi_provisioning` component (NimBLE transport, not Bluedroid — this
   device has no other use for BT/BR-EDR, so NimBLE's smaller flash/RAM
   footprint is pure upside) rather than a hand-rolled SoftAP+HTTP
   design: tapping "Pair with Phone" (`ui/provisioning_choice_screen.c`)
   calls `net/provisioning.c`'s `provisioning_start_ble()`, which starts
   advertising as `PROV_xxxxxx` (`xxxxxx` = the last 3 bytes of the
   device's Wi-Fi station MAC, so multiple Indicators stay distinguishable)
   and registers a custom protocomm endpoint (`"sensecap-creds"`) alongside
   the component's own built-in Wi-Fi-config endpoint. The iOS app's
   Settings screen has an "Add SenseCAP Indicator" row
   (`ios/SenseCAP_Weather/Views/AddIndicatorView.swift`) that scans for
   `PROV_`-prefixed BLE devices, connects (gated by a proof-of-possession
   string both sides hardcode — see `PROVISIONING_POP`/
   `IndicatorProvisioningClient.proofOfPossession`), sends this app's
   already-saved SenseCAP credentials (Keychain App ID/API Key,
   `UserDefaults` EUI) to the custom endpoint as JSON
   (`{device_eui, api_id, api_key, language}` — `language` is the app's
   own UI language, which the Indicator adopts; see "Translations"),
   and only THEN sends Wi-Fi
   credentials via the SDK's own provisioning call — that order matters,
   since a successful Wi-Fi provision tears down the whole protocomm
   service (custom endpoint included) and reboots the device straight
   into the dashboard. Built on Espressif's own `ESPProvision` Swift
   Package (`ios/SenseCAP_Weather/Networking/IndicatorProvisioningClient.swift`)
   rather than a hand-rolled protocomm/BLE client — a deliberate,
   documented exception to this repo's "Apple frameworks only" rule (see
   root [CLAUDE.md](../CLAUDE.md)'s iOS section) given how much of this
   protocol (session security handshake, protobuf-encoded Wi-Fi config
   messages) there would be to reimplement correctly from scratch.
   **Verified end to end on real hardware**: a fresh, unprovisioned
   Indicator paired with a real iPhone, joined the given Wi-Fi network,
   and booted into its dashboard. Getting there surfaced two real,
   hardware/on-phone-only bugs no amount of simulator testing or code
   review caught — both on the iOS side, both in
   `IndicatorProvisioningClient.swift`:
   - **A crash immediately after the BLE security handshake completed**
     (`EXC_BREAKPOINT` in `swift_task_checkIsolatedSwift` →
     `dispatch_assert_queue_fail`, deep inside `ESPSession.initialize()`).
     Root cause: `IndicatorProvisioningClient` is `@MainActor`, and the
     completion closures passed to `ESPDevice.connect()`/`.sendData()`/
     `.provision()` were written with no `@Sendable` annotation, so Swift
     6 implicitly compiled them as MainActor-isolated and inserted a
     runtime check that they run on the main queue — but ESPProvision
     actually invokes all of them from CoreBluetooth's own background
     delegate queue, so the check always failed. Fixed by marking every
     closure passed into the SDK `@Sendable` (and the
     `ESPDeviceConnectionDelegate` methods `nonisolated`), hopping back
     to `@MainActor` explicitly wherever SDK-state needs updating rather
     than assuming a callback's thread.
   - **Sending SenseCAP credentials always failed with "The indicator
     rejected the SenseCAP credentials: SUCCESS"** — a genuinely
     misleading message, since the reply visibly *was* "SUCCESS."
     Root cause: `custom_prov_data_handler()` (`net/provisioning.c`)
     deliberately sets `*outlen` to include the C string's NUL
     terminator, so the actual BLE reply bytes are `"SUCCESS\0"`, not
     `"SUCCESS"` — invisible once interpolated into an error message, but
     not equal to it under Swift's `==`. Fixed on the iOS side (trimming
     trailing NUL bytes before comparing) rather than changing the
     firmware's intentional, documented C-string convention.
2. **Manual entry through the screen.** `ui/manual_entry_screen.c` — a
   5-step `lv_keyboard`/`lv_textarea` wizard (Wi-Fi SSID, Wi-Fi password,
   device EUI, API ID, API Key) for anyone without a phone handy, or
   whose phone can't complete BLE pairing for some reason. Applies Wi-Fi
   credentials directly via `esp_wifi_set_config()`/`esp_wifi_start()`
   and SenseCAP credentials via `credentials_store_save()` — no BLE or
   protocomm involved at all. Compiles and has been flashed as part of
   every build in this arc, but hasn't yet been exercised step-by-step on
   physical hardware (BLE pairing was tested first).

Either way, the Indicator stores what it receives in NVS
(`main/storage/credentials_store.c` for SenseCAP credentials — the ESP32
flash key-value store, the natural analog to Keychain/`UserDefaults`
here — and the ESP-IDF Wi-Fi driver's own NVS-backed `WIFI_STORAGE_FLASH`
for Wi-Fi credentials) and never needs onboarding UI of its own beyond
this.

Display/touch bring-up itself (`main/board/display_init.c`) is **not** a
stub — it's real, calls `bsp_board_init()` plus this app's own LVGL v8
display/touch driver glue (adapted from `indicator_basis`'s
`main/lv_port.c`), and is included in the verified build above.

## Fixed after first hardware test

Twelve real, hardware-only bugs surfaced across three rounds of hardware
testing getting from "builds clean" to "actually works" — none
reproducible from source review or a clean build alone, each a lesson
for anything else added to this project later:

1. **Every boot aborted before the screen ever lit up.** The first
   flashed build had `ESP_ERROR_CHECK(wifi_connect())` where
   `wifi_connect()` was still an unconditional stub returning
   `ESP_ERR_NOT_SUPPORTED` — `ESP_ERROR_CHECK` aborts on any non-`ESP_OK`
   result, and this ran *before* `display_init()`. Symptom: the board's
   own power-on beep (hardware, unrelated to app code), then a
   permanently blank screen, panicking and rebooting in a loop behind it.
   Fixed by reordering `display_init()` first in `app_main()` (so the
   screen comes up no matter what runs after it) and giving
   `wifi_connect()` a real (menuconfig-SSID) implementation that logs
   rather than aborts on failure.
2. **LVGL isn't thread-safe, and two call sites touched it from outside
   the dedicated LVGL task with no locking:** `start_dashboard()`
   (running on `app_main()`'s own task when credentials already exist at
   boot) and `refresh_task()` (its own FreeRTOS task). Concurrent,
   unsynchronized access to LVGL's internal state from a second task
   while `lvgl_task` is mid-`lv_timer_handler()` is exactly the kind of
   bug that "usually" doesn't crash — until it does. Fixed by adding
   `display_lvgl_lock()`/`display_lvgl_unlock()` (a mutex `lvgl_task`
   holds for the duration of every `lv_timer_handler()` call, matching
   Seeed's own `lv_port.c`'s `lv_port_sem_take()`/`give()`) and wrapping
   every LVGL call made from those two places in it.
3. **A stack overflow during the first real HTTPS request.**
   `start_dashboard()` used to call `sensecap_client_fetch_device_info()`
   (a full HTTPS/TLS request) directly on whichever task called it —
   `app_main()`'s own "main task," whose stack
   (`CONFIG_ESP_MAIN_TASK_STACK_SIZE`) is only 3584 bytes by default,
   nowhere near enough for an mbedTLS handshake plus the certificate
   bundle's RSA verification math. Reproduced on hardware as a genuine
   "Guru Meditation Error: Core 0 panic'ed (Unhandled debug exception)"
   with a corrupted backtrace a few seconds after Wi-Fi connected — not a
   hypothetical, and not caught by (1) or (2)'s fixes. Fixed by splitting
   the fetch+dashboard-creation work into its own task
   (`start_dashboard_task`, 8192-byte stack) that `start_dashboard()`
   just spawns, matching the stack size `refresh_task`/`history_chart.c`'s
   `fetch_task` already used for the same reason.
4. **The RGB panel needs double-buffered "direct mode," not simple
   partial flushes — necessary, but not the whole story (see bug 6).**
   The Indicator's LCD is RGB-parallel-interface — confirmed from bsp's
   own `board_res_desc_t` (`LCD_IFACE_RGB`, real `GPIO_LCD_DATA0-15`/
   `HSYNC`/`VSYNC`/`DE`/`PCLK` pins), not proxied through the RP2040 the
   way this file originally (and wrongly) assumed from an unverified
   external source. An RGB interface means the hardware continuously
   DMA-scans a dedicated frame buffer to the physical screen at all times
   — nothing like an SPI/8080 panel that just holds whatever was last
   written — so `display_init.c`'s original single-buffer partial-flush
   approach (skipping `CONFIG_LCD_AVOID_TEAR`/`CONFIG_LCD_LVGL_DIRECT_MODE`
   as an "unnecessary simplification for a slow-updating dashboard") had
   every LVGL flush racing the live scan-out of the same memory. Fixed by
   porting `indicator_basis`'s exact direct-mode approach: the two real
   hardware frame buffers from `bsp_lcd_get_frame_buffer()`, LVGL's
   `direct_mode` flag, and `direct_mode_copy_cb()` (an exact port of
   their `lv_port_direct_mode_copy()`) to carry forward the parts of the
   frame direct-mode doesn't redraw. Genuinely necessary — but UI
   elements kept visibly jumping around the screen on their own even
   after this fix, which turned out to be bug 6's doing, not this one's.
5. **A missing Wi-Fi SSID crashed the app instead of just failing to
   connect.** `wifi_connect()` returned early — before calling
   `esp_netif_init()`/`esp_event_loop_create_default()` — whenever no
   SSID was configured. But every other network call in this app (mDNS,
   `esp_http_client`) runs unconditionally regardless of Wi-Fi state, and
   none of them fail gracefully against a TCP/IP stack that was never
   started: `assert failed: tcpip_send_msg_wait_sem ... (Invalid mbox)`,
   reboot, repeat. Fixed by moving the unconditional network-stack
   bring-up before the SSID check, so a missing SSID now just means no
   AP connection (logged) rather than a crash loop.
6. **The actual cause of the screen-jumping bug: PSRAM silently running
   at a third of its intended speed.** `sdkconfig.defaults` requested
   `CONFIG_SPIRAM_SPEED_120M`, but that Kconfig option has a quiet
   `depends on SPIRAM_MODE_QUAD || IDF_EXPERIMENTAL_FEATURES` — this
   board's PSRAM is Octal mode, and `IDF_EXPERIMENTAL_FEATURES` was never
   set, so Kconfig silently fell back to 40MHz PSRAM with no error and no
   warning. For an RGB panel doing continuous DMA scan-out from that same
   memory, running its bandwidth at a third of intended is exactly the
   kind of thing that shows up as visible, continuous screen corruption —
   which is what "jumping" actually was, independent of touch (confirmed
   by disabling the touch indev entirely and still seeing it) and
   independent of the direct-mode fix above (confirmed by flashing
   Seeed's own unmodified `indicator_basis` reference firmware to this
   same physical unit and seeing it run perfectly clean, which also ruled
   out any hardware fault). Found by diffing this project's actual
   effective `sdkconfig` against `indicator_basis`'s line-by-line rather
   than continuing to guess. Enabling `IDF_EXPERIMENTAL_FEATURES` to get
   the full 120MHz hits a separate, genuine ESP-IDF v5.3.5 compiler bug
   (a missing `CORE_CLK_240M_MODULE_CLK_80M_STR_MODE` entry in
   `mspi_timing_tuning_configs.h`) — not worth chasing exactly, so this
   pins `CONFIG_SPIRAM_SPEED_80M` instead: still double the accidental
   40MHz fallback, with no such dependency to trip over. (Touching the
   screen making the jumping visibly worse, back when that seemed like a
   real clue, is consistent with this cause too — any extra concurrent
   activity competing for the same bandwidth-starved PSRAM bus would
   worsen the contention.)
7. **Touch was mirrored on both axes — taps landed on the opposite side
   from the finger (diagonally, e.g. tapping top-left hit bottom-right),
   and the dashboard's swipe-to-change-tile direction was backwards for
   the same reason on X.** `board_res_desc_t`'s own
   `TOUCH_PANEL_INVERSE_X`/`TOUCH_PANEL_INVERSE_Y` both report false for
   this project's `CONFIG_LCD_EVB_SCREEN_ROTATION_0` (matching
   indicator_basis's own pinned rotation), but that's empirically wrong
   for this touch controller on both — confirmed incrementally: forcing
   X inversion alone fixed swipe direction, but tapping
   `history_chart.c`'s top-left "Back" button still only responded when
   tapped at the bottom-left, isolating the remaining Y half of the same
   problem. Fixed by forcing `s_touch_inverse_x = true` and
   `s_touch_inverse_y = true` in `display_init()` regardless of what the
   board descriptor reports (see its doc comment) — a targeted override
   of two fields this hardware gets wrong, not a reason to distrust
   `TOUCH_PANEL_SWAP_XY`, which wasn't observed to have the same problem.

An eighth bug surfaced on the iOS pairing side during the same session:
`IndicatorProvisioningClient` originally built its request URL from
`NetService.hostName` (an mDNS `.local` name) — `URLSession`'s resolver
doesn't reliably resolve those the way `NetService`'s own
mDNSResponder-backed discovery does, so pairing could find the device on
the network yet still fail to reach it. Fixed by resolving to the actual
IPv4 address from `NetService.addresses` instead (see
`DiscoveredIndicator.ipAddress`'s doc comment).

Three more surfaced in a later session debugging the history chart
showing no data:

9. **No NTP time sync, ever.** ESP32 has no real-time clock backed by a
   real clock source until something sets it — without a sync,
   `time(NULL)` just counts seconds since boot. `net/sensecap_client.c`'s
   `fetch_history()` computes `time_start`/`time_end` from it, so every
   request sent SenseCAP a nonsensical window — rejected outright
   ("Request parameters are invalid", confirmed via added logging).
   `net/air_quality_client.c`'s `fetch_history()` didn't even get a
   server error — it silently filtered out every real (year-2020s) point
   because they all sorted after its own bogus "now". Fixed by syncing
   over NTP (`esp_netif_sntp_init`/`_sync_wait`) right after Wi-Fi
   connects, in a new `sync_time()` in `app_main.c`.
10. **Response buffers too small for real history payloads.** A real
    measured 24h/limit=288 SenseCAP response ran ~23.7KB and a 30d/
    limit=360 response ~29.6KB (Open-Meteo's 30d air-quality history ran
    ~17.3KB) — all well past `sensecap_client.c`/`air_quality_client.c`'s
    original 12KB/16KB `RESPONSE_BUF_SIZE`s. The response was silently
    truncated mid-JSON, `cJSON_Parse` failed, and the chart showed no
    data with no obvious cause until `fetch_history()`'s own
    truncation-detection logging was added. Fixed by measuring real
    response sizes directly (via `curl`-equivalent test calls against the
    live API with real credentials) and sizing both buffers with
    headroom (40KB/24KB) instead of guessing. The SenseCAP buffer later
    grew to 96KB: once Rain Accumulation's fetch gained a 24h lead-in
    (48h, limit=576, ~47KB), 40KB truncated every rain response
    ("malformed JSON ... likely truncated" each refresh, so no rain
    history at all).
11. **That fix's own side effect: enlarging those buffers as `static`
    arrays starved mbedTLS.** A plain `static char buf[N]` lands in
    scarce internal DRAM by default, not the 8MB of PSRAM — at the sizes
    bug 10 needed, that pushed ~64KB total into internal DRAM, which then
    intermittently starved mbedTLS's own TLS connection buffers for
    whichever HTTPS request happened next. Reproduced on hardware as
    `ESP_ERR_HTTP_CONNECT` on the dashboard's very first tile-populating
    fetch — with no retry on that path, a single failure there left the
    dashboard permanently empty (no tiles ever added) until the next
    scheduled refresh 5 minutes later, which read as the device having
    frozen on a blank white screen. Fixed by allocating both buffers from
    PSRAM (`heap_caps_malloc(..., MALLOC_CAP_SPIRAM)`) per call instead
    of as `static` arrays, and by giving `refresh_task()`'s first fetch a
    short retry (3 attempts, 5s apart) so a one-off failure doesn't wait
    out the full refresh interval.

After these three, the 24h history chart is confirmed working with real
plotted data. It also used to offer 7d/30d ranges, but those never
worked reliably and were removed rather than kept as broken, undiagnosed
dead code — see "History is 24h only" below.

A twelfth bug: **tapping a tile's visible content did nothing — only a
tap landing in the narrow margin around it (which an accidental swipe
sometimes catches) opened the chart, which is why it felt like it needed
"a swipe down" to work at all.** The card `tile_create()` draws is its
own separate clickable object sitting on top of the tileview page;
`dashboard_tileview.c`'s click handler was registered on the *page*, but
LVGL hit-tests a touch to the deepest clickable object underneath it —
almost always the card itself, which had no handler attached, not the
page. Fixed by attaching a second handler directly to the card (kept the
page's own handler too, as a larger, more forgiving hit target around
the card's edges) — see `tile_card_click_cb()` in `dashboard_tileview.c`.

## History is 24h only

History charts originally offered a 24h/7d/30d range picker, mirroring
iOS's `HistoryChartView.swift`. 24h worked reliably on this device
(`chart: 96 point(s) plotted, raw value range [...]` logged and visually
confirmed on-screen); 7d and 30d consistently showed a blank graph and
were never root-caused — every attempt to capture the device's serial
log at the moment of tapping 7d/30d instead caught only the unrelated
5-minute background dashboard refresh, because timing a live capture
window against an interactive step in a remote debugging session didn't
line up reliably, and the failure itself was never actually observed in
a log. Rather than leave that as permanently broken, unreachable code,
the 7d/30d ranges (range picker UI, the `sensecap_history_range_t` enum,
and every `range` parameter threading through
`sensecap_client_fetch_history()`/`air_quality_client_fetch_history()`)
were removed outright — the app now always fetches and shows the last 24
hours, which covers this screen's actual use case. If 7d/30d history is
wanted again later, it would need to be rebuilt from scratch (and
diagnosed properly on real hardware) rather than restored from this
history — candidates worth checking first, per the last investigation:
whether the larger 7d/30d responses actually fit in the device's
available heap (not just measured against the live API from a desktop
script), whether `MAX_CHART_POINTS` or `esp_http_client`'s 15s request
timeout interact badly with larger payloads, and whether the range
buttons were even registering taps at all.

## Y-axis scale

History charts show a real-value Y-axis scale (5 labels, unit included)
in a fixed-width column to the left of the plot — added because the
chart originally had none (values were normalized for plotting but never
surfaced back to the screen). The plot itself still normalizes every
dataset into a fixed 0-1000 internal range based on its own fetched
min/max (`ui/history_chart.c`'s `apply_points_to_chart()`) — necessary
because raw values span wildly different magnitudes (Barometric Pressure
in pascals, ~100,000, vs. AQI's 0-500) and LVGL's `lv_coord_t` is a
16-bit type by default (max ~32767), so plotting a raw pascal value
would overflow the storage, not just render off-scale. The axis labels
are computed from the same real min/max the normalization uses, evenly
spaced top (highest) to bottom (lowest) via LVGL flex's
`LV_FLEX_ALIGN_SPACE_BETWEEN` — so the labels always describe the actual
data even though the plotted line itself never leaves its internal
0-1000 space. No X-axis (time) scale was requested or added.

## Rain Accumulation

SenseCAP's Rain Accumulation measurement (`4213`) is a running total
*since the station was last reset* — it can run for weeks or months
between resets, so relaying it straight through says less and less about
"how much has it actually rained" the longer the station runs. This app
used to do exactly that, on both the tile and the chart, and was the only
platform target that did; it now matches the others:

- **The tile** shows a computed rolling 24-hour total. `app_main.c`'s
  `substitute_rain_rolling_total()` replaces the raw value before the
  tiles are drawn, via one extra `list_telemetry_data` request per refresh
  cycle summed by `format/rain_accumulation.h`'s `rain_rolling_total()`.
  If that fetch fails the reading is dropped from the array — the tile
  simply doesn't appear that cycle, rather than showing the misleading raw
  figure (the same degrade-by-omission choice the other platforms make).
  The label is "Rain (Last 24h)", not "Rain Accumulation", so it reads
  correctly on its own (`format/measurement.c`). Both rain tiles — this one
  and Rainfall (hourly) — always show exactly one decimal place
  (`ui/tile.c`'s `RAIN_DECIMAL_PLACES`, passed to `format_value_into()`'s
  `decimals` argument) rather than that function's usual trailing-zero
  trimming, matching every other platform's tile formatter.
- **The chart** plots, for each point, the rain that fell in the **24
  hours ending at that point** — `rain_trailing_totals()`, applied by
  `net/history_cache.c` as it caches. Plotted raw, this measurement drew a
  line that only ever climbed, at a magnitude and baseline unrelated to
  its own tile; every point now answers the same question the tile does,
  just asked at that point's own moment, so the newest point *is* the
  tile's figure.

Three implementation details worth knowing:

- **The fetch reaches back 48 hours, not 24.** The leftmost charted point
  needs a full 24-hour window behind it too, so the cache asks
  `sensecap_client_fetch_history()` for a `lead_in_seconds` of
  `RAIN_TRAILING_WINDOW_SECONDS` (the `limit` sent to SenseCAP is scaled
  by the same proportion), then keeps only the charted window's converted
  points. The raw readings land in a PSRAM scratch buffer — sized for 48
  hours at SenseCAP's densest ~5-minute cadence, not the ~15-minute
  resolution a station typically reports at — and never on the refresh
  task's stack, for the reason bug 3 in "Fixed after first hardware test"
  documents.
- **Totals are computed against a reset-safe cumulative**, never by
  subtracting two raw readings: a raw subtraction across a station reset
  would report *negative* rainfall. `rain_accumulation.c`'s `delta_mm()`
  is the single place that rule lives, so the tile's total and the chart's
  points can't drift apart. Each window baselines on the first reading
  *inside* it, which is what keeps the chart's newest point equal to the
  tile.
- **`rain_trailing_totals()` allocates nothing.** The other platforms'
  copies build an array of running cumulatives; this one carries two
  running sums and a forward-only window index through a single pass
  instead, which matters more here than it does on a phone or a PC.

Where the history doesn't reach a full window back (a station newer than
24 hours, say), a total is computed from whatever readings exist —
under-reporting, rather than counting the raw since-reset counter as
rainfall that just fell.

**Total for the period shown.** The rain chart's Min/Max line also shows a
"Total": the rain that fell across exactly the stretch on screen (the whole
24 hours, or the zoomed-in part), updated on every zoom and scroll. The
plotted points' 24-hour windows overlap, so they can't give that figure.
Instead, `rain_trailing_totals()` can also write the running cumulative at
each output point. `net/history_cache.c` keeps those values beside the
`4213` slot, in PSRAM. `history_cache_get_rain()` copies them together with
the points under one lock, so a background refresh can't misalign the two.
`ui/history_chart.c` then subtracts the first visible point's entry from the
last one's. If either PSRAM buffer fails to allocate, the chart still works,
just without the Total.

## History is fetched continuously, not on tap

Originally, tapping a tile kicked off a fresh SenseCAP/Open-Meteo fetch
for that one measurement's 24h history, on its own dedicated FreeRTOS
task, with the chart showing a blank plot until it completed. Requested
directly: "Change the code so that history data is continuously fetched
in the same way the tiles update. Tapping on a tile should display the
latest fetched data without doing a new fetch." Now `net/history_cache.c`
holds a PSRAM-backed cache (same PSRAM-not-static-DRAM reasoning as
`net/sensecap_client.c`'s `RESPONSE_BUF_SIZE` — see "Fixed after first
hardware test" above), keyed by measurement_id (plus the `"air_quality"`
sentinel), refreshed by `app_main.c`'s `refresh_task()` right after it
updates the dashboard tiles — same background task, same 5-minute
cadence, sequentially fetching every currently-reported measurement's
history plus Air Quality. `ui/history_chart.c`'s `history_chart_show()`
is now a synchronous cache lookup: no task, no async hand-off, no
network I/O, no loading state — the chart shows whatever's cached the
instant it opens. A fetch failure for one measurement during a refresh
cycle leaves that measurement's previously cached data in place rather
than blanking it, so a single transient failure doesn't wipe out a chart
that had real data a moment ago.

## Display units (Temperature/Pressure/Wind Speed)

On-device counterpart to iOS's Units settings page
(`ios/SenseCAP_Weather/Views/SettingsView.swift`'s `UnitsSettingsView`) —
`format/unit_preferences.h`/`storage/unit_preferences_store.h` hold the
user's chosen unit per category (Celsius/Fahrenheit;
inHg/mmHg/hPa; m/s/knots/mph/km-h/Smoots-per-Fortnight), defaulting to
Fahrenheit/inHg/knots to match this app's original single-unit behavior
exactly. Both `ui/tile.c` (dashboard tiles) and `ui/history_chart.c`
(Y-axis labels) convert through the same `unit_preferences_apply()` call
before formatting a value — since every conversion here is a linear
scale and/or offset, the history chart's internal 0-1000 normalization
(see "Y-axis scale" above) doesn't need to know or care which unit is
selected; only the axis *labels* change. Selecting an option on
`ui/settings_screen.c`'s Settings page takes effect immediately and
persists to NVS; the dashboard behind that screen picks it up as soon as
the screen is dismissed (`ui/dashboard_tileview.h`'s
`dashboard_tileview_refresh_display()`, which redraws the cached
last-fetched readings without a new network fetch).

## Light/Dark appearance

On-device counterpart to iOS's Appearance settings page
(`ios/SenseCAP_Weather/Views/SettingsView.swift`'s
`AppearanceSettingsView`/`AppTheme.swift`), minus its "System" option —
this device has no OS-level appearance setting to defer to the way a
phone does, so `storage/theme_store.h` only offers Light and Dark,
defaulting to Light (this app's original, pre-this-feature appearance).
`board/display_init.c`'s `display_set_theme()` applies a choice by
re-running LVGL's built-in `lv_theme_default_init()` with the
corresponding `dark` flag, assigning it via `lv_disp_set_theme()`, and
then calling `lv_obj_report_style_change(NULL)` — that last call is
required: `lv_disp_set_theme()` alone only affects objects created
*after* the call, so without it, the dashboard (created once at boot and
never recreated wholesale) and whichever screen is currently on top of
it would keep their old-theme colors indefinitely. Applied once at boot
(after loading the saved/default theme, before any screen is created)
and again immediately on every tap of `ui/settings_screen.c`'s
Appearance row — unlike the unit-selection rows, the effect is visible
right there on the Settings screen itself, with no need to return to the
dashboard first.

## Date/time display

A small translucent label floats over the dashboard's top-left corner
(`ui/dashboard_tileview.c`'s `update_datetime_label()`), mirroring the
settings-gear button's own styling on the opposite corner — a sibling of
the tileview on the root screen, so it stays fixed in place across page
swipes and tile rebuilds. Format is fixed, not user-configurable —
requested directly: "The time should be in 24 hour format without
seconds and the date in mm/dd/yy format" — rendered via
`strftime(..., "%m/%d/%y %H:%M", ...)`, e.g. `08/25/26 15:47`. That's
the English format; a device paired from a phone in another language
(see "Translations") shows the date in that language's own order instead
— day first, `25/08/26`, `25.08.26` in German, `25-08-26` in Dutch — via
`format/i18n.h`'s `i18n_numeric_date_format()`, which the inactivity
screen's date uses too. An
`lv_timer` refreshes the label's text every 30 seconds — frequent enough
that the minute never reads more than half a minute stale, without
refreshing on every LVGL tick for no visible benefit (seconds aren't
shown).

Shown in the station's own local timezone, not UTC — originally shown in
UTC only (this app's whole process is pinned to `"UTC0"` for
`net/http_time.c`'s ISO-8601 parsing, and that pin can't change without
breaking every reading's timestamp and every history fetch's time
window), then changed after the fact: "The time and date are currently
being displayed in UTC. Change it to be displayed in devices current
time zone." `format/local_time.h`'s `local_time_now()` is how: it adds a
cached UTC-offset-in-seconds to `time(NULL)` and hands the *result* to
the same `localtime_r()`/`strftime()` calls that used to just format UTC
directly — the process's own notion of "now" (and everything else that
depends on it: `net/sensecap_client.c`'s history time windows,
`app_main.c`'s NTP-sync log line) is never touched, only what gets shown
on screen. The offset itself comes from a one-off
`air_quality_client_fetch_utc_offset_seconds()` lookup (Open-Meteo's
`timezone=auto` parameter, by the station's own registered SenseCAP
position) done once in `app_main.c`'s `start_dashboard_task()`, not
re-checked afterward — deliberately a separate, minimal request rather
than adding `timezone=auto` to the existing Air Quality fetches, which
would have silently shifted their own `time`/`hourly.time` fields into
local wall time and broken `http_time_parse_open_meteo()`'s
UTC-only assumption. One accepted limitation: since the offset is only
looked up once at boot, a station observing Daylight Saving Time will
show a display that's off by the DST delta (usually 1 hour) from
whichever transition last happened, until the next reboot re-looks it
up — solving that live would need a periodic re-lookup this feature
wasn't asked for.

Separately, `app_main.c`'s `sync_time()` now explicitly pins the
underlying NTP client's resync interval to 1 hour via
`esp_sntp_set_sync_interval()`, and logs every sync (not just the first)
through an `esp_sntp_config_t.sync_cb` callback — requested directly:
"resync the time every hour." The 1-hour cadence already matched
`CONFIG_LWIP_SNTP_UPDATE_DELAY`'s own Kconfig default, so the underlying
resync behavior didn't actually need to change; pinning it explicitly in
code instead makes that cadence a visible, intentional choice rather
than an invisible dependency on a default that could change out from
under this app.

## Inactivity screen

After a configurable period with no touch input anywhere in the app
(10 seconds by default — see "Screen timeout is configurable" below),
`ui/idle_screen.c` replaces whatever screen is currently showing (the
dashboard, a history chart, or Settings) with a minimal screen showing
only a large time (`&lv_font_montserrat_48`), a smaller date below it
(`&lv_font_montserrat_24`, same `mm/dd/yy` format as the dashboard's own
corner label), and a large current Temperature reading — requested
directly, then refined: "make the time bigger and above the date and
make the temperature bigger." The very next touch anywhere restores
whatever was showing before. Built on LVGL's own built-in activity
tracking (`lv_disp_get_inactive_time()` — every touch reading already
feeds into it automatically via `board/display_init.c`'s
`touchpad_read_cb()`), polled once a second by an `lv_timer`, so this
module needed no touch instrumentation of its own.

**Screen timeout is configurable.** Originally fixed at 10 seconds with
no way to change it; requested directly, later: "Add a setting that
allows me to set the screen timeout to one of: 10s,30s,1min,10min,off."
A fifth row, "Screen Timeout," was added to `ui/settings_screen.c`
(alongside Appearance/Temperature/Pressure/Wind Speed), backed by a new
`storage/screen_timeout_store.c/.h` — a plain NVS-backed persistence
layer, structurally identical to `storage/theme_store.c/.h`'s own
Light/Dark persistence — and two new functions on `ui/idle_screen.h`:
`idle_screen_set_timeout()` (applies a choice immediately, to the
already-running inactivity timer — same "no need to return to the
dashboard to see the effect" reasoning as the Appearance row, and see
below for what "immediately" means while already idle) and
`idle_screen_get_timeout()` (lets Settings show which option is
currently selected without its own separate NVS read — mirrors
`board/display_init.h`'s `display_get_theme()`). "Off" disables the
inactivity screen entirely rather than mapping to some very large
timeout value — `idle_timer_cb()` checks for it as its own case, before
ever comparing against `lv_disp_get_inactive_time()`. Picking Off while
the idle screen is already showing exits it immediately (both from
`idle_screen_set_timeout()` itself and, belt-and-suspenders, from the
poll loop's own next tick) rather than leaving it showing until the next
touch.

Confirmed on physical hardware (see "Status" at the top of this file):
flashed with a temporary diagnostic that called the exact same
apply-then-persist pair `screen_timeout_btn_cb()` does on a real tap,
confirming (a) the default loads as 10s when nothing was ever saved, (b)
applying a different value takes effect within the same boot — the idle
screen visibly waited for the new timeout rather than the old one, not
just accepting the call without error — and (c) reflashing the identical
build (i.e. rebooting, with no code change) correctly reloaded the
persisted value from NVS instead of falling back to the default,
confirming the setting genuinely survives a power cycle the way a real
user changing it would expect. The diagnostic was removed before the
final flash.

One real ordering constraint: `idle_screen_init()` must be called only
*after* the dashboard has already been created and loaded
(`app_main.c`'s `start_dashboard_task()` calls it right after its own
`lv_scr_load(s_dashboard)`), not any earlier at boot. Calling it earlier
would let the idle-watching timer capture LVGL's own blank placeholder
screen (active during Wi-Fi connect / provisioning-wait, which can
easily run past 10 seconds) as "the screen to restore" — the first real
touch afterward would then revert to that blank screen instead of the
dashboard, since nothing else in the app routes its own `lv_scr_load()`
calls (history chart open/close, Settings open/close) through this
module's bookkeeping. Deferring `idle_screen_init()` until the dashboard
is guaranteed to already be the active screen sidesteps this cleanly:
from that point on, every other screen transition in the app only ever
happens as a direct result of a touch (opening/closing a chart or
Settings), which itself resets the inactivity clock to zero, so this
module's internal "am I currently idle" bookkeeping never drifts out of
sync with what's actually on screen.

The 48pt Montserrat font this screen needs (`CONFIG_LV_FONT_MONTSERRAT_48`
in `sdkconfig.defaults`) is new — every other screen in this app tops
out at 24pt (`ui/tile.c`'s reading values, `ui/history_chart.c`'s Y-axis
labels). Adding a new font to `sdkconfig.defaults` requires a full
`sdkconfig` regen (`idf.py set-target esp32s3`) to actually take effect —
an existing `sdkconfig` doesn't pick up new `sdkconfig.defaults` lines on
its own. (At the time this paragraph was originally written, Wi-Fi
credentials were also Kconfig-baked, so this regen wiped them back to
empty too, needing manual reapplication afterward — that Kconfig-based
stand-in is gone now that real credential provisioning exists, see
"Credential provisioning" above, so a regen today only affects
in-flash settings like this font choice.)

## Tile order

Settings → **Tile Order** (`ui/tile_order_screen.c`) lists every dashboard
tile in its current order — SenseCAP readings, Air Quality, and the four
onboard-sensor tiles — with ▲/▼ buttons on each row and a **Reset** button.
Buttons rather than drag handles (as the iOS/macOS apps use): dragging a row
on this small touchscreen is much less reliable than tapping. Each move is
saved at once and the dashboard is rebuilt behind the page, so it's already
rearranged on Back.

The order lives in NVS (`storage/tile_order_store.c`, namespace
`sensecap_order`, key `order`) as comma-joined tile IDs — the same form and
rules as the other apps' `TileOrder`: tiles in the saved order first, any
others after them in the default order (readings by
`measurement_priority_rank()`, then Air Quality, then the onboard tiles),
and IDs of tiles that are temporarily missing are kept so those tiles return
to their place. It's loaded once at boot (`tile_order_store_init()`) and
applied by `ui/dashboard_tileview.c`'s `rebuild_tiles()`. The order is this
device's own — it isn't pushed from the iPhone app.

Each row also has an eye button that hides or shows the tile. A hidden tile
stays listed, dimmed with a closed eye, and keeps its place, and
`rebuild_tiles()` leaves it off the dashboard. Hidden tiles are kept in the
same NVS namespace under key `hidden`, in the same comma-joined form.
**Reset** is enabled when there's a custom order *or* a hidden tile, and
restores both.

## Trends and feels-like

The same extra tile lines as the iOS app (see
[`ios/README.md`](../ios/README.md)'s "Trends and feels-like"), drawn as
extra lines of each tile's existing low/high label, so they add no layout
gap:

- **3-hour trend** on Temperature and Barometric Pressure, e.g.
  "+1.2 hPa in 3h" (`format/trend.c`). It's computed from the 24-hour
  history `net/history_cache.h` already holds, so it needs no extra
  request, and uses the same 3-hour window, 45-minute tolerance and
  conversion rules. An ASCII `-` stands in for the typographic minus,
  which the built-in Montserrat fonts don't include.
- **"Feels like"** on the SenseCAP Temperature tile
  (`format/feels_like.c`): the same NWS wind-chill and heat-index rules.

## Station warnings

An orange box at the bottom of the dashboard warns when the station has
stopped reporting, SenseCAP reports it offline, or its battery is low
(`format/station_health.c`). These are the same rules as the apps'
`StationHealth`. Staleness is judged from the cached readings' own times,
so the box also appears while every fetch is failing. The online, battery
and report-interval values come from `sensecap_client_fetch_station_status()`
(`view_device_running_status`), fetched after the readings on each
5-minute refresh. If that fetch fails, the box keeps the last status it
had. It's re-checked every minute along with the clock.

## Brightness and night dimming

Settings has two more rows:

- **Brightness:** 25 / 50 / 75 / 100 %, default 100 %.
- **Night Dimming:** Off / 9p-6a / 10p-7a / 11p-7a, default Off.

`board/backlight.c` takes over the backlight pin (GPIO 45) as LEDC PWM:
timer 0, channel 0, 13-bit at 5 kHz. The BSP's own `bsp_led_init()` is
commented out for this board, so that channel is free. `ui/night_dim.c`
applies the choices:

- **Daytime:** the chosen brightness.
- **Inside the night window**, in the station's local time: 10 % while the
  idle screen is showing. A touch brings normal brightness back until the
  next timeout.
- **Screen Timeout Off:** there's no idle screen, so the backlight stays
  dimmed for the whole night window.

Both choices are saved in NVS (`storage/brightness_store.c`, namespace
`sensecap_bright`, keys `level` and `night`). The saved brightness is
applied right after the display comes up, so a dimmed setting doesn't
flash full brightness at boot. If PWM setup fails, the backlight stays at
the BSP's full-on level.

**Not yet verified on hardware.** These features compile (`idf.py build`),
and the trend, feels-like and warning formatting were host-tested with the
same values as the other platforms' tests, but this build hasn't been
flashed. The backlight PWM in particular needs a check on a real device.

## Station cards

After the tile pages, two more swipeable pages carry the station cards
(`ui/station_cards.c`), the same as the other platforms' (see
[ios/README.md](../ios/README.md)'s "Station cards"), except radar:

- **Sun & Moon + Derived** — sunrise, sunset, day length, moonrise, moonset,
  the moon's phase (a lit disc drawn pixel by pixel on a PSRAM-backed
  `lv_canvas`) and the next full and new moon. Beside it: heat index, wind
  chill, 24-hour and month-to-date degree days, and Hargreaves ET₀.
- **Records + Wind Rose** — the record high, low, gust and wettest day; and a
  16-sector, five-band wind rose of the cached 24 hours, also drawn on a
  canvas.

The maths is in four pure-C modules with no ESP-IDF or LVGL dependency:
`format/astronomy.c`, `format/derived.c`, `format/wind_rose.c` and
`format/day_records.c`, all ports of the Swift files. Local days use the
cached UTC offset (`local_time_utc_offset_seconds()`, so the same DST caveat
as "Date/time display"). Every input comes from what a refresh cycle
already holds: the latest readings, `net/history_cache.h`'s 24-hour series
and ranges, and the records.

**Records** are kept in NVS (`storage/records_store.c`, namespace
`sensecap_rec`), one 24-byte summary per local day. Each refresh cycle
backfills **one** missing day, newest first, back to 90 days, using three
`list_telemetry_data` requests (Temperature, Wind Gust, Rain
Accumulation) through the new `sensecap_client_fetch_history_range()`. That
fills the 90 days in about 7½ hours. The NVS partition is only 24 KB and
shared with Wi-Fi provisioning, so the store keeps at most 120 days (about
2.9 KB) and drops the oldest past that. It's cleared when the device EUI
changes. Today's running figures come from the history cache; today's rain is
the rise in the cached rain cumulative since local midnight.

The card pages are rebuilt with the tiles. `rebuild_tiles()` now restores
whichever page was being viewed, so the 5-minute refresh no longer snaps the
screen back to the first page.

**No radar.** The Indicator has neither a map library nor the PNG-decoding
and memory budget for animated tile layers, so the Radar card isn't ported.

**Host tests.** `host_tests/run.sh` builds `host_tests/test_format.c`
against the `format/` maths modules and `format/i18n.c` with the host's C
compiler (no ESP-IDF),
and checks the same reference values as the Swift and C# suites:
```
bash indicator/host_tests/run.sh
```

Status: flashed to and verified on hardware. The first flash crashed on
every refresh while building the Wind Rose card: its band legend formatted
a `double` with `%.0f` through `lv_label_set_text_fmt()`, but LVGL's own
printf is built without float support (`CONFIG_LV_SPRINTF_USE_FLOAT` off),
so the following `%s` read half the double as a pointer (a LoadStoreError
panic). The legend now formats with libc `snprintf()`. Never pass floats to
`lv_label_set_text_fmt()`/`lv_snprintf()` in this firmware. The card pages
also start 48 px down (`PAGE_TOP_INSET`), below the floating date/time box
and settings button, which otherwise covered the card titles.

## Translations

The firmware's text is shown in French, German, Spanish, Italian, Dutch,
Brazilian or European Portuguese, or English, like the other platforms.
The Indicator has no system language to follow, so it uses its paired
phone's: the iOS app adds its own UI language (`"fr"`, `"pt-BR"`, …,
`Bundle.main.preferredLocalizations.first`) to the credentials JSON it
sends during BLE pairing, `net/provisioning.c` saves it through
`storage/language_store.h` and applies it at once, and `app_main.c`
reloads it at boot before any screen is built. A device set up through
"Enter Manually", or paired from an app build older than this feature,
stays in English; re-pairing from the phone changes the language.

- **Lookups.** `format/i18n.h`'s `tr("Sunrise")` returns the current
  language's text for an English string, or the string itself when there
  is no entry. printf-style strings are keyed with their specifiers
  (`tr("Feels like %s")`), and every translation keeps the same
  specifiers in the same order, since C's printf can't reorder arguments.
  Labels that live in English data tables (measurement names, moon-phase
  names, compass points, settings options) are translated where they're
  displayed, so `format/`'s English output — and the host tests that check
  it — are unchanged. `create_card()`/`add_row()`/`add_note()` in
  `ui/station_cards.c` and `add_category()` in `ui/settings_screen.c`
  translate their text themselves.
- **The table.** `format/i18n_strings.c` lists every string with its
  seven translations, sorted by `strcmp()` on the English text, since
  `tr()` binary-searches it. Its translations were produced alongside
  the other platforms' (same wording for the same strings), but the file
  is maintained by hand from here on. To add a string, insert an entry in
  sorted position; `host_tests/` fails if the table is out of order or a
  translation's specifiers differ from its key's. Units (`hPa`, `km/h`, …)
  have no entry and show unchanged.
- **Dates.** `day_records_format_day()` (the Records and Sun & Moon cards)
  uses `i18n_format_month_day()`'s own month names ("31 oct.",
  "31. Okt.", "31 de out."), because newlib's `strftime` `%b` only knows
  English. The dashboard and inactivity-screen dates, and the station
  warning's "since" date, use `i18n_numeric_date_format()` (see
  "Date/time display").
- **Fonts.** LVGL's built-in Montserrat fonts carry only ASCII, "°", "•"
  and the `LV_SYMBOL_*` icons, so accented letters would render as
  blanks. `fonts/sensecap_latin_14.c`/`_24.c` hold just the extra glyphs
  — Latin-1 Supplement (U+00A0–U+00FF), "œ"/"Œ", en/em dashes, curly
  quotes, "…" and "−" — drawn from the same Montserrat Medium at the
  same size and 4 bpp, with the built-in font as their LVGL `fallback`
  for everything else. They replace `lv_font_montserrat_14`/`_24`
  everywhere, including as the theme's default font
  (`board/display_init.c`), and add about 16 KB of flash. The 48 px font
  stays built-in: it only shows the idle screen's digits. The fonts are
  generated by `tools/gen_latin_font.py` (needs Pillow; run it with the
  path to Seeed's checked-out
  `components/lvgl/scripts/built_in_font/Montserrat-Medium.ttf` and
  `indicator/main/fonts`). A translation may only use characters those
  fonts can draw; anything else renders blank.
- **Not translated:** `ESP_LOG` output (serial console only), and numbers,
  which keep a decimal point in every language.

## Layout

```
indicator/
  README.md
  CMakeLists.txt              — top-level project file; EXTRA_COMPONENT_DIRS
                                 points at the sibling SenseCAP_Indicator_ESP32 clone
  sdkconfig.defaults           — pinned board/IDF config (target: esp32s3)
  partitions.csv                — flash partition table (app + nvs + phy_init)
  main/
    CMakeLists.txt
    idf_component.yml          — lvgl managed dependency (idf itself pins the
                                  version range; wifi_provisioning/mbedtls/etc
                                  are built-in ESP-IDF components, see CMakeLists.txt)
    app_main.c                 — boot sequence: NVS, Wi-Fi, display, provisioning-or-dashboard
    board/
      display_init.c/.h        — bsp_board_init() + this app's LVGL v8 port layer
      backlight.c/.h           — LEDC PWM on the backlight pin (see "Brightness
                                  and night dimming" above)
    net/
      http_time.c/.h           — shared ISO-8601/Open-Meteo timestamp parsing
      sensecap_client.c/.h     — view_latest_telemetry_data / list_telemetry_data /
                                  view_devices / view_device_running_status over
                                  HTTPS + Basic auth — mirrors
                                  SenseCAPClient.swift / _common.py's fetch_sensecap
      air_quality_client.c/.h  — Open-Meteo air-quality fetch — mirrors
                                  AirQualityClient.swift / _air_quality.py; also the
                                  one-off local-timezone-offset lookup (see
                                  "Date/time display" above)
      history_cache.c/.h       — PSRAM-backed 24h-history cache, refreshed on the
                                  same 5-minute cadence as the tiles (see "History
                                  is fetched continuously, not on tap" above)
      provisioning.c/.h        — BLE Wi-Fi + SenseCAP credential pairing via
                                  ESP-IDF's wifi_provisioning component (see
                                  "Credential provisioning" above)
    sensor/
      cobs.c/.h                 — Consistent Overhead Byte Stuffing codec, ported
                                  from Seeed's reference firmware (see "Onboard
                                  sensor tiles" above)
      onboard_sensor.c/.h       — RP2040 UART link: CO2/TVOC/temperature/humidity
                                  from the Indicator's own onboard sensor package
                                  (see "Onboard sensor tiles" above)
      onboard_sensor_history.c/.h — local, PSRAM-backed 24h rolling history for
                                  those same four readings, sampled every 5
                                  minutes (see "Onboard sensor tiles" above);
                                  not net/history_cache.h — no network fetch
                                  involved
    storage/
      credentials_store.c/.h   — NVS wrapper for EUI/App ID/API Key —
                                  the analog to KeychainStore.swift
      unit_preferences_store.c/.h — NVS wrapper for the Temperature/Pressure/
                                  Wind Speed unit choices (see "Display units" above)
      theme_store.c/.h         — NVS wrapper for the Light/Dark choice (see
                                  "Light/Dark appearance" above)
      screen_timeout_store.c/.h — NVS wrapper for the inactivity screen's
                                  timeout choice (see "Inactivity screen" above's
                                  "Screen timeout is configurable")
      tile_order_store.c/.h    — NVS wrapper + in-memory copy of the saved
                                  dashboard tile order and hidden tiles (see
                                  "Tile order" above)
      brightness_store.c/.h    — NVS wrapper for Brightness / Night Dimming (see
                                  "Brightness and night dimming" above)
      records_store.c/.h       — NVS per-day summaries behind the Records card,
                                  one backfilled per refresh (see "Station cards")
      language_store.c/.h      — NVS wrapper for the UI language tag sent at
                                  pairing (see "Translations")
    format/
      measurement.c/.h         — measurement_id -> label/unit/LVGL-symbol table —
                                  mirrors Measurement.swift / _measurements.py
      unit_conversion.c/.h     — °C<->°F, Pa<->mmHg/inHg, m/s<->knots/mph/kph —
                                  mirrors UnitConversion.swift / _weather_readings.py
      unit_preferences.c/.h    — in-memory unit-preference cache + measurement-id-
                                  aware apply logic — mirrors UnitPreferences.swift
                                  + ReadingFormatter
      local_time.c/.h          — cached UTC offset + local_time_now() for display
                                  code (see "Date/time display" above)
      trend.c/.h               — 3-hour trend line (see "Trends and feels-like")
      feels_like.c/.h          — wind chill / heat index (same section)
      station_health.c/.h      — the warning box's text (see "Station warnings")
      astronomy.c/.h           — sun/moon rise, set and phase (see "Station cards")
      derived.c/.h             — heat index, wind chill, degree days, ET0 (same)
      wind_rose.c/.h           — 16-sector × 5-band wind binning (same)
      day_records.c/.h         — per-day summaries and the records computed
                                  from them (same)
      i18n.c/.h                — tr() lookup, language tags, localized dates
                                  (see "Translations")
      i18n_strings.c           — the translation table tr() searches (same)
    fonts/
      sensecap_fonts.h         — sensecap_latin_14/24 declarations (same)
      sensecap_latin_14.c/24.c — generated accented-letter supplements to the
                                  built-in Montserrat fonts (same)
    ui/
      provisioning_choice_screen.c/.h — first-boot "Pair with Phone" /
                                  "Enter Manually" chooser (see "Credential
                                  provisioning" above)
      manual_entry_screen.c/.h — 5-step on-screen keyboard wizard for the
                                  "Enter Manually" mechanism (see "Credential
                                  provisioning" above)
      dashboard_tileview.c/.h  — lv_tileview, 3x3 grid of tiles per page, plus the
                                  floating settings-gear button and date/time label
      tile.c/.h                — one reading's tile content (label/value/icon)
      station_cards.c/.h       — the Sun & Moon/Derived and Records/Wind Rose
                                  pages after the tiles (see "Station cards")
      history_chart.c/.h       — lv_chart line chart, fixed 24h window, mirrors
                                  HistoryChartView.swift minus its range picker;
                                  reads net/history_cache.h, never fetches itself
      settings_screen.c/.h     — on-device Settings page: Appearance +
                                  Temperature/Pressure/Wind Speed + Screen Timeout +
                                  Brightness + Night Dimming
                                  (see "Display units", "Light/Dark appearance",
                                  and "Inactivity screen" above), plus a
                                  Tile Order button
      tile_order_screen.c/.h   — Settings → Tile Order: ▲/▼ + eye (hide) rows +
                                  Reset (see "Tile order" above)
      night_dim.c/.h           — applies Brightness / Night Dimming to the
                                  backlight (see "Brightness and night dimming")
      idle_screen.c/.h         — configurable-timeout inactivity screen (10s
                                  default): large time, smaller date, large
                                  temperature (see "Inactivity screen" above)
```

## Next steps

Display/touch/network/credential-provisioning-via-BLE-pairing are all
confirmed working end to end on physical hardware — stable dashboard,
real tiles, real Air Quality data, touch responsive, no rendering
artifacts, 24h history chart plotting real data (see "Fixed after first
hardware test" above for how many rounds that took), and a real iPhone
pairing with a fresh Indicator over BLE, joining Wi-Fi, and reaching the
dashboard (see "Credential provisioning" above for the two real bugs
that on-phone test surfaced). What's left:

1. Exercise the "Enter Manually" wizard (`ui/manual_entry_screen.c`)
   step-by-step on physical hardware — it compiles and flashes cleanly
   but hasn't been tapped through on a real device yet.
2. The four onboard sensor tiles (see "Onboard sensor tiles" above) have
   been flashed to and run on physical hardware, with all four readings
   — CO2, TVOC, indoor temperature, and indoor humidity — confirmed
   arriving and decoding correctly with real, plausible, live-varying
   values, and their local 24h history sampling confirmed correctly
   growing over real elapsed time (see "Status" at the top of this
   file). One follow-up remains: let a unit run uninterrupted for a full
   24 hours to observe the local history's 288-point rollover actually
   happen live (reviewed carefully in code, but never exercised in real
   time — see `onboard_sensor_history.c`'s `append_point()`).
3. The Screen Timeout setting (see "Inactivity screen" above) has also
   been confirmed working on physical hardware — default, immediate
   apply, and persistence across a reboot all verified via a temporary
   diagnostic exercising the real Settings-tap code path.
4. **Common to every feature above added after this file's original
   "verified on hardware" status**: nobody has actually looked at the
   physical screen for any of it. Every single verification pass this
   session — the onboard sensor tiles, their history charts, and the
   Screen Timeout setting — was done entirely by watching the serial log
   over USB; there's no way to simulate a touchscreen tap remotely.
   Real data was confirmed flowing correctly all the way through to
   whatever LVGL renders, but what that rendering actually *looks like*
   (layout, legibility, the new Screen Timeout row's placement among the
   other four, the history charts' appearance) has not been confirmed by
   anyone looking at the device — **except one**, reported directly:
   "When I look at the settings box the currently selected value should
   be in a different color or dulled out or something like that." The
   selected-option styling on every Settings row (`ui/settings_screen.c`'s
   `select_button()`/`add_category()`) had only ever relied on LVGL's
   default theme's own `LV_STATE_CHECKED` look — an untested assumption
   (this whole screen's rendering had never actually been looked at
   before this report), and evidently too subtle to read as "selected"
   at a glance. Fixed with an explicit style: solid background and white
   text on the selected button, applied directly rather than left to the
   theme. First tried `LV_PALETTE_BLUE` (matching `ui/history_chart.c`'s
   own chart-line color, this app's one other deliberate accent choice);
   changed on request, immediately after, to forest green specifically
   (`0x228B22`, the standard web/X11 color by that name — an explicit
   `lv_color_hex()`, not an `LV_PALETTE_*` swatch, since LVGL's built-in
   palette has no forest-green entry). Confirmed to build clean and boot
   without incident on physical hardware after each change; the visual
   result itself — like everything else in this item — has not been
   independently re-confirmed by looking at the screen, only reported as
   fixed based on the description of what was
   wrong.
