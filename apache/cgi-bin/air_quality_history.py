#!/usr/bin/env python3
"""CGI endpoint: GET /air_quality_history

Backs the history chart on current_weather.py's Air Quality tile. Wraps
Open-Meteo's air-quality API for a preset range and returns compact JSON in
the same shape as weather_history.py, so the frontend reuses the same
chart-rendering code for both SenseCAP measurements and this non-SenseCAP
value.

Query params:
    range (required) one of: 24h, 7d, 30d
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _air_quality import get_air_quality_history


def main():
    try:
        config = common.load_config()
        params = common.get_query_params()
        range_key = common.require_param(params, "range")

        lat, lon = config.get("latitude"), config.get("longitude")
        if lat is None or lon is None:
            raise common.ApiError(400, "Set latitude/longitude in config.ini's [location] section to enable this chart.")

        result = get_air_quality_history(lat, lon, range_key)
        common.respond_json(200, result)
    except common.ApiError as exc:
        common.respond_json(exc.status, {"error": exc.message})
    except Exception as exc:  # pragma: no cover - defensive fallback
        common.respond_json(500, {"error": f"Unexpected error: {exc}"})


if __name__ == "__main__":
    main()
