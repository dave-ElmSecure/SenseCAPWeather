// Consistent Overhead Byte Stuffing — see cobs.h for what this is and why
// this project has its own copy. The algorithm below is Seeed's own
// (examples/indicator_basis/main/util/cobs.c in
// SenseCAP_Indicator_ESP32), carried over essentially unchanged since
// it's already proven correct against this exact RP2040 firmware; only
// doc comments have been rewritten to this project's own verbose style.

#include "cobs.h"

// See cobs.h for this function's full argument/return-value contract.
//
// How it works: COBS replaces every 0x00 byte in the source with a
// "distance to the next 0x00 (or end of data)" length code, so the
// encoded output never contains a literal 0x00 — the very first byte of
// the output is itself such a length code (pointing at the first 0x00 in
// the source, or past the end if there is none), which is why the
// destination write pointer starts one byte ahead of the code-byte write
// pointer (dst_write_ptr = dst_code_write_ptr + 1) and why a "found a
// zero byte" or "hit 254 non-zero bytes in a row" event both finalize
// the current code byte and start a new one.
cobs_encode_result cobs_encode(void *dst_buf_ptr, size_t dst_buf_len, const void *src_ptr, size_t src_len)
{
    cobs_encode_result result = {0, COBS_ENCODE_OK};
    const uint8_t *src_read_ptr = src_ptr;
    const uint8_t *src_end_ptr = src_read_ptr + src_len;
    uint8_t *dst_buf_start_ptr = dst_buf_ptr;
    uint8_t *dst_buf_end_ptr = dst_buf_start_ptr + dst_buf_len;
    // Where the current length code byte will be written once its run
    // finishes (patched in place below, after the run's actual length is
    // known).
    uint8_t *dst_code_write_ptr = dst_buf_ptr;
    // Where the next literal (non-zero) source byte will be written —
    // always one byte ahead of dst_code_write_ptr, reserving room for
    // that pending length code.
    uint8_t *dst_write_ptr = dst_code_write_ptr + 1;
    uint8_t src_byte = 0;
    // Running count (including the eventual length-code byte itself) of
    // the current run of non-zero bytes since the last code byte was
    // started. Starts at 1 (the code byte position itself counts toward
    // COBS's 1-254 length-code range); reset to 1 every time a code byte
    // is finalized.
    uint8_t search_len = 1;

    if ((dst_buf_ptr == NULL) || (src_ptr == NULL)) {
        result.status = COBS_ENCODE_NULL_POINTER;
        return result;
    }

    if (src_len != 0) {
        for (;;) {
            if (dst_write_ptr >= dst_buf_end_ptr) {
                result.status |= COBS_ENCODE_OUT_BUFFER_OVERFLOW;
                break;
            }

            src_byte = *src_read_ptr++;
            if (src_byte == 0) {
                // A source 0x00 ends the current run: the length code
                // written here (search_len) tells the decoder exactly
                // how many bytes to copy verbatim before re-inserting a
                // 0x00 of its own.
                *dst_code_write_ptr = search_len;
                dst_code_write_ptr = dst_write_ptr++;
                search_len = 1;
                if (src_read_ptr >= src_end_ptr) {
                    break;
                }
            } else {
                *dst_write_ptr++ = src_byte;
                search_len++;
                if (src_read_ptr >= src_end_ptr) {
                    break;
                }
                if (search_len == 0xFF) {
                    // 254 non-zero bytes in a row is the longest run a
                    // single length code can describe (codes are 1-254;
                    // 0xFF here is one past that, since search_len
                    // already counts the not-yet-written code byte
                    // itself) — force a new code byte rather than
                    // overflow the encoding.
                    *dst_code_write_ptr = search_len;
                    dst_code_write_ptr = dst_write_ptr++;
                    search_len = 1;
                }
            }
        }
    }

    if (dst_code_write_ptr >= dst_buf_end_ptr) {
        result.status |= COBS_ENCODE_OUT_BUFFER_OVERFLOW;
        dst_write_ptr = dst_buf_end_ptr;
    } else {
        *dst_code_write_ptr = search_len;
    }

    result.out_len = dst_write_ptr - dst_buf_start_ptr;
    return result;
}

// See cobs.h for this function's full argument/return-value contract.
//
// Inverse of cobs_encode() above: each length code byte tells this
// function how many literal bytes follow before the next (implied,
// re-inserted) 0x00 — except a full-length code of 0xFE, which means
// "254 literal bytes with NO 0x00 to re-insert after them" (the run that
// hit cobs_encode()'s 0xFF-forces-a-new-code-byte case above, which never
// actually saw a source 0x00 to justify inserting one back).
cobs_decode_result cobs_decode(void *dst_buf_ptr, size_t dst_buf_len, const void *src_ptr, size_t src_len)
{
    cobs_decode_result result = {0, COBS_DECODE_OK};
    const uint8_t *src_read_ptr = src_ptr;
    const uint8_t *src_end_ptr = src_read_ptr + src_len;
    uint8_t *dst_buf_start_ptr = dst_buf_ptr;
    uint8_t *dst_buf_end_ptr = dst_buf_start_ptr + dst_buf_len;
    uint8_t *dst_write_ptr = dst_buf_ptr;
    size_t remaining_bytes;
    uint8_t src_byte;
    uint8_t i;
    uint8_t len_code;

    if ((dst_buf_ptr == NULL) || (src_ptr == NULL)) {
        result.status = COBS_DECODE_NULL_POINTER;
        return result;
    }

    if (src_len != 0) {
        for (;;) {
            len_code = *src_read_ptr++;
            if (len_code == 0) {
                // A literal 0x00 length-code byte can only mean this
                // "COBS frame" wasn't one — sensor/onboard_sensor.c's
                // caller already stripped every real 0x00 delimiter
                // before calling here, so seeing one mid-frame means the
                // data was corrupted or the framing got out of sync.
                result.status |= COBS_DECODE_ZERO_BYTE_IN_INPUT;
                break;
            }
            len_code--; // the byte itself doesn't count toward its own run length

            remaining_bytes = src_end_ptr - src_read_ptr;
            if (len_code > remaining_bytes) {
                result.status |= COBS_DECODE_INPUT_TOO_SHORT;
                len_code = remaining_bytes;
            }

            remaining_bytes = dst_buf_end_ptr - dst_write_ptr;
            if (len_code > remaining_bytes) {
                result.status |= COBS_DECODE_OUT_BUFFER_OVERFLOW;
                len_code = remaining_bytes;
            }

            for (i = len_code; i != 0; i--) {
                src_byte = *src_read_ptr++;
                if (src_byte == 0) {
                    result.status |= COBS_DECODE_ZERO_BYTE_IN_INPUT;
                }
                *dst_write_ptr++ = src_byte;
            }

            if (src_read_ptr >= src_end_ptr) {
                break;
            }

            // Re-insert the 0x00 this run's length code stood in for —
            // except after a maximal (0xFE, i.e. 254-byte) run, which
            // cobs_encode() only ever emits when it hit the run-length
            // limit, not because a real source 0x00 followed.
            if (len_code != 0xFE) {
                if (dst_write_ptr >= dst_buf_end_ptr) {
                    result.status |= COBS_DECODE_OUT_BUFFER_OVERFLOW;
                    break;
                }
                *dst_write_ptr++ = 0;
            }
        }
    }

    result.out_len = dst_write_ptr - dst_buf_start_ptr;
    return result;
}
