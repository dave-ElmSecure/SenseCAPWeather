#!/usr/bin/env python3
"""CGI endpoint: GET /list_telemetry_data

Proxies SenseCAP's "historical telemetry data" API. Returns raw
timestamped readings for a device over a time range.

Query params:
    device_eui     (optional if set as `device_eui` in config.ini) device identifier
    channel_index  (optional) specific channel to query
    measurement_id (optional) specific sensor measurement ID
    limit          (optional) max number of records to return
    time_start     (optional) range start, epoch milliseconds
    time_end       (optional) range end, epoch milliseconds
"""
import os
import sys

# Make sibling modules (the `_common` helper, etc.) importable regardless of
# the CGI process's working directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common


def build_request(params, config):
    """Translate this endpoint's CGI query params into a SenseCAP API request.

    Args:
        params: dict of parsed CGI query-string parameters for the current
            request.
        config: dict of settings loaded from config.ini; used here only for
            its `device_eui` fallback value.

    Returns:
        A 2-tuple `(endpoint_name, query)` — the SenseCAP Device Data API
        path segment to call and the query dict to send it, as expected by
        `common.run()`.
    """
    query = {
        # Required by the SenseCAP API; falls back to config.ini's
        # `device_eui` when the caller doesn't supply one explicitly.
        "device_eui": common.require_param_or_default(params, "device_eui", config["device_eui"]),
        # Narrows the response to one channel; omitted means "all channels".
        "channel_index": common.optional_param(params, "channel_index"),
        # Narrows the response to one sensor measurement type; omitted
        # means "all measurements".
        "measurement_id": common.optional_param(params, "measurement_id"),
        # Caps the number of records SenseCAP returns; omitted means
        # SenseCAP applies its own default cap.
        "limit": common.optional_param(params, "limit"),
        # Inclusive range start, epoch milliseconds. Omitted means SenseCAP
        # applies its own default range.
        "time_start": common.optional_param(params, "time_start"),
        # Inclusive range end, epoch milliseconds. Omitted means SenseCAP
        # applies its own default range.
        "time_end": common.optional_param(params, "time_end"),
    }
    return "list_telemetry_data", query


if __name__ == "__main__":
    # Entry point when Apache/mod_cgi executes this file directly.
    # No `fetch=` override — uncached, per CLAUDE.md's rule that
    # time-ranged/history endpoints stay uncached.
    common.run(build_request)
