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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common


def build_request(params, config):
    query = {
        "device_eui": common.require_param_or_default(params, "device_eui", config["device_eui"]),
        "channel_index": common.optional_param(params, "channel_index"),
        "measurement_id": common.optional_param(params, "measurement_id"),
    }
    return "view_latest_telemetry_data", query


if __name__ == "__main__":
    common.run(build_request, fetch=common.fetch_sensecap_cached)
