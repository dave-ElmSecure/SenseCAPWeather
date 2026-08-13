#!/usr/bin/env python3
"""CGI endpoint: GET /weather_history

Backs the history chart on current_weather.py. Wraps SenseCAP's
list_telemetry_data for one measurement over a preset range, applying the
same unit conversions as the latest-reading pages so the chart's units match
the tile it was opened from. Returns compact JSON, not a SenseCAP passthrough
(see _weather_readings.fetch_history).

Query params:
    device_eui     (optional if set as `device_eui` in config.ini) device identifier
    measurement_id (required) which measurement to chart
    range          (required) one of: 24h, 7d, 30d
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _weather_readings import fetch_history


def main():
    try:
        config = common.load_config()
        params = common.get_query_params()
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])
        measurement_id = common.require_param(params, "measurement_id")
        range_key = common.require_param(params, "range")

        result = fetch_history(config, device_eui, measurement_id, range_key)
        common.respond_json(200, result)
    except common.ApiError as exc:
        common.respond_json(exc.status, {"error": exc.message})
    except Exception as exc:  # pragma: no cover - defensive fallback
        common.respond_json(500, {"error": f"Unexpected error: {exc}"})


if __name__ == "__main__":
    main()
