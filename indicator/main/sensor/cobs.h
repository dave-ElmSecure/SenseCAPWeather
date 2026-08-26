#pragma once

// Consistent Overhead Byte Stuffing (COBS) — encode/decode a byte string
// so it contains no embedded 0x00 bytes, letting 0x00 be used as an
// unambiguous frame delimiter on a byte stream. Ported essentially
// verbatim from Seeed's own SenseCAP_Indicator_ESP32 reference firmware
// (examples/indicator_basis/main/util/cobs.c, a small, public-domain-
// style, app-private utility — every example in that repo vendors its
// own copy rather than sharing it as a bsp component, so this project
// follows the same pattern instead of adding it to the bsp
// EXTRA_COMPONENT_DIRS reference — see ../../CMakeLists.txt) — needed
// because this app's onboard_sensor.h link to the RP2040 co-processor
// speaks the exact same COBS-framed UART protocol that reference
// firmware's esp32_rp2040_comm_task() does (see sensor/onboard_sensor.c's
// doc comment for the full protocol). Only doc comments/naming have been
// adjusted to match this project's own conventions; the algorithm itself
// is untouched, since it's already proven correct against this exact
// hardware pairing (the RP2040 side is Seeed's own firmware, unmodified
// by this project).

#include <stdint.h>
#include <stdlib.h>

// Upper bound, in bytes, on how large a COBS-encoded buffer can be for a
// source string of src_len bytes — one extra overhead byte per 254
// source bytes (COBS's worst case), rounded up. Not used directly by
// sensor/onboard_sensor.c (which only decodes RP2040-sourced frames and
// encodes small, fixed-size outgoing command frames well under this
// bound), but kept here since it's part of the original utility's public
// contract.
#define COBS_ENCODE_DST_BUF_LEN_MAX(SRC_LEN) ((SRC_LEN) + (((SRC_LEN) + 253u) / 254u))
// Upper bound, in bytes, on how large a COBS-decoded buffer can be for an
// encoded string of src_len bytes — decoding never expands data, and the
// one required overhead byte disappears, so this is just src_len - 1 (0
// for an empty input).
#define COBS_DECODE_DST_BUF_LEN_MAX(SRC_LEN) (((SRC_LEN) == 0) ? 0u : ((SRC_LEN) - 1u))

// Byte offset an in-place encode (encoding a buffer into itself) would
// need between the true source data and the start of the buffer, to
// leave room for encoding overhead bytes written behind it. Unused by
// this project (sensor/onboard_sensor.c always encodes into a separate
// destination buffer), kept for parity with the original utility.
#define COBS_ENCODE_SRC_OFFSET(SRC_LEN) (((SRC_LEN) + 253u) / 254u)

// Outcome of a cobs_encode() call. COBS_ENCODE_OK is the only status
// sensor/onboard_sensor.c's small, fixed-size outgoing command frames
// are ever expected to produce; the others exist for the general-purpose
// contract this utility was ported with.
typedef enum {
    COBS_ENCODE_OK = 0x00,
    COBS_ENCODE_NULL_POINTER = 0x01,
    COBS_ENCODE_OUT_BUFFER_OVERFLOW = 0x02
} cobs_encode_status;

// Result of cobs_encode(): how many bytes were written to the
// destination buffer, and whether it succeeded.
typedef struct {
    // Number of bytes actually written to dst_buf_ptr. Meaningful even
    // when status != COBS_ENCODE_OK (the encoder writes as much as fits
    // before detecting overflow); callers here only ever act on this
    // when status == COBS_ENCODE_OK.
    size_t out_len;
    cobs_encode_status status;
} cobs_encode_result;

// Outcome of a cobs_decode() call. sensor/onboard_sensor.c treats
// anything other than COBS_DECODE_OK as "drop this frame, wait for the
// next one" — a single corrupted UART frame (noise, a mid-stream
// connection, etc.) is expected to happen occasionally and isn't fatal.
typedef enum {
    COBS_DECODE_OK = 0x00,
    COBS_DECODE_NULL_POINTER = 0x01,
    COBS_DECODE_OUT_BUFFER_OVERFLOW = 0x02,
    COBS_DECODE_ZERO_BYTE_IN_INPUT = 0x04,
    COBS_DECODE_INPUT_TOO_SHORT = 0x08
} cobs_decode_status;

// Result of cobs_decode(): how many bytes were written to the
// destination buffer, and whether it succeeded.
typedef struct {
    // Number of bytes actually written to dst_buf_ptr. Meaningful even
    // when status != COBS_DECODE_OK, same caveat as
    // cobs_encode_result.out_len above.
    size_t out_len;
    cobs_decode_status status;
} cobs_decode_result;

#ifdef __cplusplus
extern "C" {
#endif

// COBS-encodes src_ptr/src_len into dst_buf_ptr.
// dst_buf_ptr: destination buffer; must not be NULL. May alias src_ptr
// only if offset by at least COBS_ENCODE_SRC_OFFSET(src_len) bytes (not
// used that way anywhere in this project).
// dst_buf_len: capacity of dst_buf_ptr in bytes. Must be at least
// COBS_ENCODE_DST_BUF_LEN_MAX(src_len) for the call to succeed; a smaller
// buffer produces COBS_ENCODE_OUT_BUFFER_OVERFLOW with as much of the
// result as fit written to dst_buf_ptr.
// src_ptr: the raw bytes to encode; must not be NULL. May contain 0x00
// bytes freely — that's the whole point of COBS.
// src_len: number of bytes at src_ptr. Any value, including 0.
// Returns: a cobs_encode_result — see its field docs above.
cobs_encode_result cobs_encode(void *dst_buf_ptr, size_t dst_buf_len, const void *src_ptr, size_t src_len);

// Decodes a COBS-encoded byte string back into its original bytes.
// dst_buf_ptr: destination buffer; must not be NULL.
// dst_buf_len: capacity of dst_buf_ptr in bytes. Must be at least
// COBS_DECODE_DST_BUF_LEN_MAX(src_len) for the call to succeed; a
// smaller buffer produces COBS_DECODE_OUT_BUFFER_OVERFLOW with as much
// of the result as fit written to dst_buf_ptr.
// src_ptr: one already-framed COBS packet (i.e. everything between two
// 0x00 delimiters on the wire, NOT including either delimiter) — must
// not be NULL, and must contain no embedded 0x00 bytes (a well-formed
// COBS frame never does; sensor/onboard_sensor.c's UART reader is what
// guarantees this precondition by splitting on 0x00 before calling
// here).
// src_len: number of bytes at src_ptr. Any value, including 0.
// Returns: a cobs_decode_result — see its field docs above.
cobs_decode_result cobs_decode(void *dst_buf_ptr, size_t dst_buf_len, const void *src_ptr, size_t src_len);

#ifdef __cplusplus
}
#endif
