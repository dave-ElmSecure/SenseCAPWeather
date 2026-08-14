#!/usr/bin/env python3
"""CGI endpoint: GET /air_quality_history

Backs the history chart on current_weather.py's Air Quality tile. Wraps
Open-Meteo's air-quality API for a preset range and returns compact JSON in
the same shape as weather_history.py, so the frontend reuses the same
chart-rendering code for both SenseCAP measurements and this non-SenseCAP
value. The location used is the station's own registered position on
SenseCAP (see _device_position.py), not a config.ini setting.

Query params:
    device_eui (optional if set as `device_eui` in config.ini) device identifier
    range      (required) one of: 24h, 7d, 30d
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _air_quality import get_air_quality_history
from _device_position import get_device_position


def main():
    try:
        config = common.load_config()
        params = common.get_query_params()
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])
        range_key = common.require_param(params, "range")

        lat, lon = get_device_position(device_eui, config)

        result = get_air_quality_history(lat, lon, range_key)
        common.respond_json(200, result)
    except common.ApiError as exc:
        common.respond_json(exc.status, {"error": exc.message})
    except Exception as exc:  # pragma: no cover - defensive fallback
        common.respond_json(500, {"error": f"Unexpected error: {exc}"})


if __name__ == "__main__":
    main()
