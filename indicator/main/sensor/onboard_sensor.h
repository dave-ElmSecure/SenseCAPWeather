#pragma once

#include <stdbool.h>
#include "esp_err.h"

// The SenseCAP Indicator's onboard environmental-sensor package (CO2 +
// TVOC, built into the Indicator unit itself, plus temperature/humidity
// from a separate probe accessory that plugs into an external port on
// the device via cable), read over a dual-MCU UART link rather than
// directly by this app — a distinct data source from everything else in
// this codebase, which otherwise only ever talks to SenseCAP/Open-Meteo
// over Wi-Fi. See indicator/README.md's "Onboard sensor tiles" section
// for the full design writeup (why this needed a new UART/COBS link
// instead of an I2C driver, why only 4 of the 6 physical readings this
// protocol supports are surfaced, why these tiles have no history chart,
// and why this was previously out of scope — see that README's earlier
// "Scope for v1" note this section replaces).
//
// Confirmed fully working on real hardware (see that same README
// section's "Status" entry): all four readings — CO2, TVOC, indoor
// temperature, indoor humidity — arrive and decode correctly, with real,
// plausible, live-varying values. Getting there took a real debugging
// detour worth knowing about if this module is ever touched again: an
// initial round of testing found only CO2/TVOC packets ever arriving,
// across a clean, continuous 6-minute capture logging every packet — no
// PKT_TYPE_SENSOR_SHT41_TEMP/_HUMIDITY packet (nor the SCD41's own
// 0xB0/0xB1 temp/humidity) showed up at all. That looked, at the time,
// like strong evidence the probe itself was CO2+TVOC-only hardware — a
// direct I2C probe of this board's *other* possible onboard temperature
// source (the bmp3xx barometric sensor bsp's own reference code wires up
// on a different board variant than this project's D1 — see
// sensecap_indicator_board.c's `CONFIG_LCD_BOARD_SENSECAP_INDICATOR_WXM`
// gate) even failed with a genuine I2C communication failure, seemingly
// corroborating it. The actual cause was simpler and entirely physical:
// the external temperature/humidity probe was plugged into the wrong
// port on the device. Once correctly connected, all four readings
// arrived immediately with no code changes — this module's
// SHT41-handling code, structurally identical to its CO2/TVOC handling
// the whole time, had simply never been tested against a
// properly-connected probe until then. Kept as a lesson: a clean,
// thorough software-side investigation can still reach the wrong
// conclusion if the actual fault is a physical connection outside what
// that investigation can see.
//
// Hardware topology: this device is dual-MCU (see board/display_init.h's
// doc comment) — the ESP32-S3 this app runs on drives the LCD directly,
// but the onboard sensor chips (a Sensirion SCD41 for CO2 + its own
// temperature/humidity and a TVOC sensor, both built into the unit, plus
// a Sensirion SHT41 for a second, dedicated ambient temperature/humidity
// reading via the external probe described above) are wired to
// the RP2040 co-processor instead, not to this MCU at all. The RP2040
// polls them itself and streams readings to the ESP32-S3 as small
// COBS-framed (see sensor/cobs.h) packets over a plain UART link — fixed
// wiring on this exact board (GPIO 19/20, 115200 8N1, no flow control),
// confirmed from Seeed's own reference firmware
// (SenseCAP_Indicator_ESP32's examples/indicator_basis/main/model/
// indicator_sensor.c, which this module's protocol constants and framing
// were read from — that repo's own bsp component has no I2C driver for
// these sensor chips at all, since the RP2040 side already owns that
// bus; see this project's CMakeLists.txt for why the bsp component
// itself is referenced rather than vendored). Each packet is one byte of
// packet-type tag followed by a little-endian float payload; this
// module's parser dispatches on the tag and stores the float into the
// matching field of a shared, mutex-protected onboard_sensor_data_t.
//
// Independent of Wi-Fi/SenseCAP entirely — onboard_sensor_init() can run
// (and does — see app_main.c) before Wi-Fi comes up, and readings keep
// arriving continuously via UART regardless of Wi-Fi/provisioning state,
// unlike every other data source in this app.

// One snapshot of the onboard sensor package's most recently received
// readings — returned by onboard_sensor_get(). Each reading has its own
// independent `_valid` flag rather than one whole-struct flag, since the
// four packet types arrive as separate, asynchronous UART messages (at
// whatever cadence the RP2040/sensor chips themselves use — not
// synchronized with each other, and not controlled by this app), so it's
// entirely normal for some to already be valid while others are still
// waiting on their first packet, e.g. immediately after boot.
typedef struct {
    // True once at least one PKT_TYPE_SENSOR_SCD41_CO2 packet has been
    // received since boot; false (co2_ppm meaningless) until then.
    bool co2_valid;
    // CO2 concentration, in parts per million, from the onboard SCD41 —
    // typical indoor range roughly 400-2000 ppm; only meaningful when
    // co2_valid is true.
    float co2_ppm;
    // True once at least one PKT_TYPE_SENSOR_TVOC_INDEX packet has been
    // received since boot; false (tvoc_index meaningless) until then.
    bool tvoc_valid;
    // Sensirion VOC Index — a unitless, self-relative air-quality index
    // (typical range 0-500, with 100 representing that sensor's own
    // recent baseline, not an absolute concentration) from the onboard
    // TVOC sensor chip; only meaningful when tvoc_valid is true.
    float tvoc_index;
    // True once at least one PKT_TYPE_SENSOR_SHT41_TEMP packet has been
    // received since boot; false (temp_c meaningless) until then.
    bool temp_valid;
    // Ambient temperature, in degrees Celsius, from the onboard SHT41 —
    // this app's own "Indoor Temperature" reading, deliberately sourced
    // from the SHT41 rather than the SCD41's own temperature output (see
    // this header's top doc comment / indicator/README.md for why: the
    // SCD41's own temp/humidity readings run measurably warmer due to
    // that chip's self-heating during CO2 sampling, and Seeed's own
    // reference firmware makes the identical choice — see
    // indicator_sensor.c's PKT_TYPE_SENSOR_SHT41_TEMP/HUMIDITY-only
    // SENSOR_DATA_TEMP/HUMIDITY mapping there). Only meaningful when
    // temp_valid is true.
    float temp_c;
    // True once at least one PKT_TYPE_SENSOR_SHT41_HUMIDITY packet has
    // been received since boot; false (humidity_pct meaningless) until
    // then.
    bool humidity_valid;
    // Relative humidity, in percent (0-100), from the onboard SHT41; see
    // temp_c's doc comment above for why this app uses the SHT41's
    // reading rather than the SCD41's own. Only meaningful when
    // humidity_valid is true.
    float humidity_pct;
} onboard_sensor_data_t;

// Starts the RP2040 UART link: installs the UART driver on the fixed
// GPIO 19/20 pins this board wires the ESP32-S3-to-RP2040 link to,
// starts a background FreeRTOS task that reads/COBS-decodes/dispatches
// incoming packets forever, and sends the one outgoing command
// (PKT_TYPE_CMD_POWER_ON) the RP2040's own firmware needs before it
// starts streaming sensor packets at all (mirrors
// esp32_rp2040_comm_task()'s own startup sequence in Seeed's reference
// firmware).
//
// Safe to call before Wi-Fi/provisioning — this link has nothing to do
// with either. Must be called exactly once, before onboard_sensor_get()
// is ever called elsewhere (readings simply stay `_valid == false` until
// this has run and the RP2040 has sent its first packet of each type;
// nothing crashes if onboard_sensor_get() were somehow called first, but
// no caller in this app does that).
//
// Takes no arguments.
// Returns: ESP_OK once the UART driver is installed and the background
// task is running (not once any sensor data has actually arrived — that
// happens asynchronously afterward). A non-ESP_OK return means the UART
// driver itself failed to install (e.g. driver already installed on this
// port, or out of memory for its ring buffers) — this app treats that as
// non-fatal, same as history_cache_init()'s own failure handling: the
// rest of the dashboard still works, just with the four onboard-sensor
// tiles permanently showing their "no data yet" placeholder (see
// ui/tile.h's tile_create_onboard_sensor()).
esp_err_t onboard_sensor_init(void);

// Thread-safe snapshot read of the most recently received onboard sensor
// readings — called periodically (independent of the 5-minute
// SenseCAP/Open-Meteo refresh cycle — see ui/dashboard_tileview.c) to
// keep the four onboard-sensor tiles current.
// out: pointer to the onboard_sensor_data_t this call fills in; must not
// be NULL. Overwritten completely on every call (not merged with
// whatever the caller already had).
// Returns: nothing (void) — there's no failure mode once
// onboard_sensor_init() has succeeded; a field simply stays `_valid ==
// false` until its first packet arrives.
void onboard_sensor_get(onboard_sensor_data_t *out);
