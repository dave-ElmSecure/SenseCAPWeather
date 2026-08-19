#!/usr/bin/env python3
"""CGI endpoint: GET /view_latest_telemetry_data

Proxies SenseCAP's "latest telemetry data" API. Returns the most recent
reading(s) for a device.

Query params:
    device_eui     (optional if set as `device_eui` in config.ini) device identifier
    channel_index  (optional) specific channel to query
    measurement_id (optional) specific sensor measurement ID
"""
import os
import sys

# Make sibling modules (the `_common` helper, etc.) importable regardless of
# the CGI process's working directory: Apache's mod_cgi runs this script
# with cwd set to wherever the request came from, not this file's directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common


def build_request(params, config):
    """Translate this endpoint's CGI query params into a SenseCAP API request.

    Args:
        params: dict of parsed CGI query-string parameters for the current
            request (as returned by `common.get_query_params()`).
        config: dict of settings loaded from config.ini (as returned by
            `common.load_config()`); used here only for its `device_eui`
            fallback value.

    Returns:
        A 2-tuple `(endpoint_name, query)` where `endpoint_name` is the
        SenseCAP Device Data API path segment to call and `query` is the
        dict of query parameters to send it, as expected by
        `common.run()`/`common.fetch_sensecap_cached()`.
    """
    query = {
        # Required by the SenseCAP API; falls back to config.ini's
        # `device_eui` when the caller doesn't supply one explicitly.
        "device_eui": common.require_param_or_default(params, "device_eui", config["device_eui"]),
        # Narrows the response to one channel; omitted (None) means "all
        # channels" as far as SenseCAP is concerned.
        "channel_index": common.optional_param(params, "channel_index"),
        # Narrows the response to one sensor measurement type; omitted
        # (None) means "all measurements".
        "measurement_id": common.optional_param(params, "measurement_id"),
    }
    return "view_latest_telemetry_data", query


if __name__ == "__main__":
    # Entry point when Apache/mod_cgi executes this file directly.
    # `common.run` drives the whole request/response lifecycle (parsing the
    # query string, calling `build_request`, fetching from SenseCAP, and
    # writing the HTTP response); `fetch=common.fetch_sensecap_cached` opts
    # this endpoint into the 5-minute cache described in the repo's
    # CLAUDE.md, since "latest telemetry" only changes on SenseCAP's own
    # ~5-minute refresh cadence.
    common.run(build_request, fetch=common.fetch_sensecap_cached)
