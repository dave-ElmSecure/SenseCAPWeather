#include "onboard_sensor.h"

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/uart.h"
#include "esp_log.h"
#include "cobs.h"

// ESP_LOG tag for every log line this file emits. Fixed string, never
// changes at runtime.
static const char *TAG = "onboard_sensor";

// UART port number and GPIO pins the ESP32-S3-to-RP2040 link uses on
// this exact board — fixed hardware wiring, not configurable, and not
// this app's own choice: these are the same pin numbers Seeed's own
// reference firmware (SenseCAP_Indicator_ESP32's examples/
// indicator_basis/main/model/indicator_sensor.c) uses for the identical
// link on the identical board. UART2, since UART0 is the USB/console
// port `idf.py monitor` reads and UART1 isn't wired to anything on this
// board.
#define RP2040_UART_PORT (UART_NUM_2)
#define RP2040_UART_TXD_PIN (19)
#define RP2040_UART_RXD_PIN (20)
// Fixed baud rate this link runs at — the RP2040 firmware's own choice,
// not negotiated; must match exactly.
#define RP2040_UART_BAUD_RATE (115200)

// Size, in bytes, of both the raw UART read buffer and the COBS-decode
// scratch buffer below. Meaning/range: every packet this protocol sends
// is tiny (1 tag byte + a 4-byte float, COBS-encoded to at most 6-7
// bytes), so 512 bytes comfortably holds many packets' worth of
// backlog if this task is ever scheduled a little late — matches Seeed's
// own reference firmware's identical BUF_SIZE for this same link, a
// value already proven adequate on real hardware.
#define RP2040_UART_BUF_SIZE 512

// Command byte this app sends once, right after installing the UART
// driver, to tell the RP2040 firmware to start streaming sensor
// readings — its firmware waits for this before it begins polling its
// sensor chips at all (mirrors Seeed's reference firmware's own
// `__cmd_send(PKT_TYPE_CMD_POWER_ON, NULL, 0)` call in
// esp32_rp2040_comm_task()). This app never sends the RP2040's other
// commands (collect-interval, beep on/off, shutdown, power-off) — it has
// no beeper/shutdown UI, and the RP2040's own default collection cadence
// is fine for this app's purposes (see this file's top-of-task comment
// for the observed cadence).
#define PKT_TYPE_CMD_POWER_ON 0xA4

// Incoming packet-type tags this app understands — a subset of the
// RP2040 firmware's full set (see indicator/README.md's "Onboard sensor
// tiles" section for the full list this app deliberately doesn't use:
// PKT_TYPE_SENSOR_SCD41_TEMP/HUMIDITY, the SCD41's own less-accurate,
// self-heated temperature/humidity output). Every one of these packets'
// payload is a 4-byte little-endian IEEE-754 float, occupying bytes
// [1..4] of the decoded frame (byte 0 is the tag itself).
#define PKT_TYPE_SENSOR_SCD41_CO2 0xB2    // float, parts per million
#define PKT_TYPE_SENSOR_SHT41_TEMP 0xB3   // float, degrees Celsius
#define PKT_TYPE_SENSOR_SHT41_HUMIDITY 0xB4 // float, percent relative humidity
#define PKT_TYPE_SENSOR_TVOC_INDEX 0xB5   // float, unitless VOC index

// The live, shared onboard-sensor snapshot — written only by
// rp2040_comm_task() (this file's own background task) as packets
// arrive, read only through onboard_sensor_get()'s locked copy. Guarded
// by s_data_mutex; never read/written directly from outside this file.
static onboard_sensor_data_t s_data;
// Guards every read/write of s_data — rp2040_comm_task() (the writer, on
// its own FreeRTOS task) and onboard_sensor_get() (the reader, called
// from ui/dashboard_tileview.c's periodic refresh timer, which runs on
// lvgl_task) run on different tasks, so without this a reader could
// observe a torn struct (e.g. a `_valid` flag already set but its float
// field only half-written — not atomic on this architecture). Created
// once by onboard_sensor_init(); NULL before that.
static SemaphoreHandle_t s_data_mutex;

// Sends one command frame to the RP2040 — COBS-encodes {cmd byte} (this
// app never sends a command with a payload, unlike the RP2040 protocol's
// general contract, since PKT_TYPE_CMD_POWER_ON is the only command this
// app issues) and writes it to the UART, terminated by the 0x00 frame
// delimiter cobs_encode() itself never produces.
// cmd: the command byte to send (this file only ever passes
// PKT_TYPE_CMD_POWER_ON).
// Returns: nothing (void) — a failure here (UART write error, which
// uart_write_bytes() would only produce for programmer-error-shaped
// reasons like a bad port number, not a transient hardware condition)
// is not specially handled; this app has no fallback command path
// regardless.
static void send_command(uint8_t cmd)
{
    uint8_t encoded[4]; // COBS_ENCODE_DST_BUF_LEN_MAX(1) == 2; generous headroom
    cobs_encode_result result = cobs_encode(encoded, sizeof(encoded), &cmd, sizeof(cmd));
    if (result.status != COBS_ENCODE_OK) {
        ESP_LOGE(TAG, "send_command: cobs_encode failed (status 0x%02x)", result.status);
        return;
    }
    // The 0x00 delimiter itself: not part of cobs_encode()'s output (it
    // never emits one), and required so the RP2040's own decoder knows
    // where this frame ends.
    uint8_t delimiter = 0x00;
    uart_write_bytes(RP2040_UART_PORT, encoded, result.out_len);
    uart_write_bytes(RP2040_UART_PORT, &delimiter, sizeof(delimiter));
}

// Dispatches one fully COBS-decoded packet — copies its float payload
// into the matching field of s_data (under s_data_mutex) and marks that
// field valid. Any tag not in this file's known set (including the
// SCD41's own temperature/humidity tags this app deliberately doesn't
// surface — see this file's top doc comment) is silently ignored, same
// as an unrecognized tag would be by Seeed's own reference firmware's
// switch statement.
// payload: the decoded frame; must not be NULL.
// len: number of valid bytes in `payload`. A tag whose expected 4-byte
// float payload doesn't fully fit (len < 5) is ignored rather than
// reading past the buffer — matches Seeed's reference firmware's own
// `if (len < (sizeof(data.vaule) + 1)) break;` guard per packet type.
// Returns: nothing (void).
static void handle_packet(const uint8_t *payload, size_t len)
{
    if (len < 5) { // 1 tag byte + 4-byte float
        return;
    }
    uint8_t tag = payload[0];
    float value;
    memcpy(&value, &payload[1], sizeof(value));

    xSemaphoreTake(s_data_mutex, portMAX_DELAY);
    switch (tag) {
    case PKT_TYPE_SENSOR_SCD41_CO2:
        // Logged only on the invalid->valid transition (i.e. once, the
        // first time this reading is ever received after boot) — real,
        // on-hardware confirmation that the RP2040 link is actually
        // alive and this app is correctly receiving/decoding its
        // packets, without logging every one of these forever (they
        // arrive continuously, same reasoning as the default case
        // below not logging at all).
        if (!s_data.co2_valid) {
            ESP_LOGI(TAG, "first CO2 reading received: %.1f ppm", (double)value);
        }
        s_data.co2_ppm = value;
        s_data.co2_valid = true;
        break;
    case PKT_TYPE_SENSOR_TVOC_INDEX:
        if (!s_data.tvoc_valid) {
            ESP_LOGI(TAG, "first TVOC reading received: index %.1f", (double)value);
        }
        s_data.tvoc_index = value;
        s_data.tvoc_valid = true;
        break;
    case PKT_TYPE_SENSOR_SHT41_TEMP:
        if (!s_data.temp_valid) {
            ESP_LOGI(TAG, "first indoor temperature reading received: %.1f C", (double)value);
        }
        s_data.temp_c = value;
        s_data.temp_valid = true;
        break;
    case PKT_TYPE_SENSOR_SHT41_HUMIDITY:
        if (!s_data.humidity_valid) {
            ESP_LOGI(TAG, "first indoor humidity reading received: %.1f %%RH", (double)value);
        }
        s_data.humidity_pct = value;
        s_data.humidity_valid = true;
        break;
    default:
        // Includes PKT_TYPE_SENSOR_SCD41_TEMP/HUMIDITY (0xB0/0xB1) and
        // anything else the RP2040 firmware might send that this app
        // has no use for — not logged, since these arrive continuously
        // and logging every one would flood the console.
        break;
    }
    xSemaphoreGive(s_data_mutex);
}

// Background FreeRTOS task: owns the UART port for its whole lifetime
// (this app never stops it), reading raw bytes, splitting them on the
// 0x00 frame delimiter, COBS-decoding each frame, and dispatching it via
// handle_packet(). Runs forever; never returns.
//
// Framing approach mirrors Seeed's own reference firmware's
// esp32_rp2040_comm_task() exactly: each uart_read_bytes() call's chunk
// is scanned for 0x00 bytes, each 0x00-delimited span between them is
// COBS-decoded as one frame. One accepted limitation carried over from
// that reference implementation: a frame that happens to straddle two
// separate uart_read_bytes() calls (its 0x00 delimiter arriving in a
// later read than its first byte) is not reassembled — the partial span
// is decoded (and likely fails, or produces garbage that handle_packet()
// then discards via its own length/tag checks) rather than being
// buffered and completed on the next read. Not expected to matter in
// practice: at 115200 baud, one of these packets (well under 10 bytes
// on the wire) transmits in under a millisecond, and this task's own
// per-iteration UART read call (see the blocking-read timeout comment
// below) reliably drains everything the RP2040 has sent well before the
// next one arrives, the same way it does for Seeed's own firmware.
//
// One deliberate deviation from that reference implementation: it polls
// uart_read_bytes() with a 1-tick timeout that evaluates to 0 ticks at
// this project's default 100Hz tick rate (`1 / portTICK_PERIOD_MS` is an
// integer-division 1/10 == 0), making it a non-blocking poll that spins
// this task at its full scheduling quantum forever, pegging one CPU core
// continuously for no benefit (SCD41/SHT41/TVOC readings arrive on the
// order of seconds apart, not sub-millisecond). This task instead blocks
// for up to RP2040_UART_READ_TIMEOUT_MS per read, letting FreeRTOS
// actually sleep this task between bytes — still far shorter than any
// real inter-packet gap, so no latency is added in practice.
// arg: FreeRTOS task pvParameters; unused (this task needs no
// parameters — it owns RP2040_UART_PORT/s_data unconditionally).
// Returns: nothing — this is a FreeRTOS task entry point; never returns.
#define RP2040_UART_READ_TIMEOUT_MS 20
static void rp2040_comm_task(void *arg)
{
    (void)arg;

    // Raw bytes read from the UART this iteration, and the COBS-decoded
    // result of one 0x00-delimited span of it — static (not stack-local)
    // purely to keep this task's own stack small; only ever touched from
    // this one task, so there's no cross-task-safety concern despite
    // being static.
    static uint8_t raw_buf[RP2040_UART_BUF_SIZE];
    static uint8_t decoded_buf[RP2040_UART_BUF_SIZE];

    send_command(PKT_TYPE_CMD_POWER_ON);

    for (;;) {
        int len = uart_read_bytes(RP2040_UART_PORT, raw_buf, sizeof(raw_buf) - 1,
                                   pdMS_TO_TICKS(RP2040_UART_READ_TIMEOUT_MS));
        if (len <= 0) {
            continue;
        }

        uint8_t *span_start = raw_buf;
        uint8_t *chunk_end = raw_buf + len;
        while (span_start < chunk_end) {
            uint8_t *span_end = span_start;
            while (span_end < chunk_end && *span_end != 0x00) {
                span_end++;
            }

            cobs_decode_result decoded = cobs_decode(decoded_buf, sizeof(decoded_buf), span_start, span_end - span_start);
            if (decoded.status == COBS_DECODE_OK && decoded.out_len > 0) {
                handle_packet(decoded_buf, decoded.out_len);
            }

            span_start = span_end + 1; // skip past the 0x00 delimiter itself
        }
    }
}

// See onboard_sensor.h for this function's full argument/return-value
// contract.
esp_err_t onboard_sensor_init(void)
{
    s_data_mutex = xSemaphoreCreateMutex();
    if (s_data_mutex == NULL) {
        ESP_LOGE(TAG, "failed to create data mutex");
        return ESP_ERR_NO_MEM;
    }
    memset(&s_data, 0, sizeof(s_data));

    uart_config_t uart_config = {
        .baud_rate = RP2040_UART_BAUD_RATE,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };

    esp_err_t err = uart_driver_install(RP2040_UART_PORT, RP2040_UART_BUF_SIZE * 2, 0, 0, NULL, 0);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "uart_driver_install failed: %s", esp_err_to_name(err));
        return err;
    }
    err = uart_param_config(RP2040_UART_PORT, &uart_config);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "uart_param_config failed: %s", esp_err_to_name(err));
        return err;
    }
    err = uart_set_pin(RP2040_UART_PORT, RP2040_UART_TXD_PIN, RP2040_UART_RXD_PIN, UART_PIN_NO_CHANGE,
                        UART_PIN_NO_CHANGE);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "uart_set_pin failed: %s", esp_err_to_name(err));
        return err;
    }

    // 4096-byte stack: this task does no HTTPS/TLS (unlike
    // app_main.c's network tasks, which need 8192 for exactly that
    // reason — see app_main.c's start_dashboard_task() doc comment), just
    // UART reads and small fixed-size COBS decodes, matching Seeed's own
    // reference firmware's identical stack size for this same task.
    BaseType_t created = xTaskCreate(rp2040_comm_task, "rp2040_comm", 4096, NULL, tskIDLE_PRIORITY + 2, NULL);
    if (created != pdPASS) {
        ESP_LOGE(TAG, "failed to create rp2040_comm task");
        return ESP_ERR_NO_MEM;
    }

    ESP_LOGI(TAG, "onboard sensor UART link started (port %d, GPIO %d/%d)", RP2040_UART_PORT, RP2040_UART_TXD_PIN,
             RP2040_UART_RXD_PIN);
    return ESP_OK;
}

// See onboard_sensor.h for this function's full argument/return-value
// contract.
void onboard_sensor_get(onboard_sensor_data_t *out)
{
    if (s_data_mutex == NULL) {
        // onboard_sensor_init() never ran (or failed before creating the
        // mutex) — report "nothing valid yet" rather than reading
        // s_data unsynchronized.
        memset(out, 0, sizeof(*out));
        return;
    }
    xSemaphoreTake(s_data_mutex, portMAX_DELAY);
    *out = s_data;
    xSemaphoreGive(s_data_mutex);
}
