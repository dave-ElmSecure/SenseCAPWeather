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

# Make sibling modules (the `_common`/`_air_quality`/`_device_position`
# helpers, etc.) importable regardless of the CGI process's working
# directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _air_quality import get_air_quality_history
from _device_position import get_device_position


def main():
    """Handle one CGI invocation of this endpoint end to end.

    Loads config, parses the query string, resolves the device EUI and its
    registered SenseCAP position, delegates to
    `_air_quality.get_air_quality_history` for the actual Open-Meteo
    fetch/shaping, and writes the HTTP response — either the successful
    JSON payload, a structured error for a known `common.ApiError`, or a
    generic 500 for anything unexpected. Takes no arguments and returns
    nothing; all input/output happens through the CGI environment
    (`common.get_query_params`) and stdout (`common.respond_json`).
    """
    try:
        config = common.load_config()
        params = common.get_query_params()
        # Required to look up the device's registered position; falls back
        # to config.ini's `device_eui` when the caller doesn't supply one.
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])
        # Preset lookback window for the chart; must be one of "24h", "7d",
        # "30d" (validated/interpreted inside `get_air_quality_history`).
        range_key = common.require_param(params, "range")

        # Air quality is location-based, not device-measurement-based, so
        # look up where this device is physically registered on SenseCAP
        # rather than querying a SenseCAP measurement directly.
        lat, lon = get_device_position(device_eui, config)

        result = get_air_quality_history(lat, lon, range_key)
        common.respond_json(200, result)
    except common.ApiError as exc:
        # A known, well-formed failure (bad params, upstream error
        # response, etc.) — surface its status/message as-is.
        common.respond_json(exc.status, {"error": exc.message})
    except Exception as exc:  # pragma: no cover - defensive fallback
        # Anything unforeseen: don't crash the CGI process silently, report
        # a generic 500 with the exception text for debugging.
        common.respond_json(500, {"error": f"Unexpected error: {exc}"})


if __name__ == "__main__":
    # Entry point when Apache/mod_cgi executes this file directly.
    main()
