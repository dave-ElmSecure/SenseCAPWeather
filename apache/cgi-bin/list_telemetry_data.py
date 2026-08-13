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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common


def build_request(params, config):
    query = {
        "device_eui": common.require_param_or_default(params, "device_eui", config["device_eui"]),
        "channel_index": common.optional_param(params, "channel_index"),
        "measurement_id": common.optional_param(params, "measurement_id"),
        "limit": common.optional_param(params, "limit"),
        "time_start": common.optional_param(params, "time_start"),
        "time_end": common.optional_param(params, "time_end"),
    }
    return "list_telemetry_data", query


if __name__ == "__main__":
    common.run(build_request)
