#!/usr/bin/env python3
"""CGI endpoint: GET /aggregate_chart_points

Proxies SenseCAP's "segmented/aggregated data" API. Returns averaged
readings bucketed into time intervals, suitable for charting.

Query params:
    device_eui     (optional if set as `device_eui` in config.ini) device identifier
    channel_index  (optional) specific channel to query
    measurement_id (optional) specific sensor measurement ID
    interval       (optional) bucket length in minutes (SenseCAP default: 60)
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
        # Bucket width, in minutes, that SenseCAP averages readings into.
        # Omitted means SenseCAP applies its own default (60 minutes).
        "interval": common.optional_param(params, "interval"),
        # Inclusive range start, epoch milliseconds. Omitted means SenseCAP
        # applies its own default range.
        "time_start": common.optional_param(params, "time_start"),
        # Inclusive range end, epoch milliseconds. Omitted means SenseCAP
        # applies its own default range.
        "time_end": common.optional_param(params, "time_end"),
    }
    return "aggregate_chart_points", query


if __name__ == "__main__":
    # Entry point when Apache/mod_cgi executes this file directly.
    # No `fetch=` override, so `common.run` uses its uncached default
    # fetcher — this is a time-ranged/history-style endpoint, and per the
    # repo's CLAUDE.md those are intentionally left uncached.
    common.run(build_request)
