#!/usr/bin/env python3
"""CGI endpoint: GET /weather_history

Backs the history chart on current_weather.py. Wraps SenseCAP's
list_telemetry_data for one measurement over a preset range, applying the
same unit conversions as the latest-reading pages so the chart's units match
the tile it was opened from. Returns compact JSON, not a SenseCAP passthrough
(see _weather_readings.fetch_history).

Rain Accumulation ("4213") is the one measurement not returned as the values
SenseCAP reports: those are a since-station-reset running counter, so each
point is returned as the rain that fell in the 24 hours ending at that point
instead — see _weather_readings.rain_trailing_totals().

Query params:
    device_eui     (optional if set as `device_eui` in config.ini) device identifier
    measurement_id (required) which measurement to chart
    range          (required) one of: 24h, 7d, 30d
"""
import os
import sys
import time

# Make sibling modules (the `_common`/`_weather_readings` helpers, etc.)
# importable regardless of the CGI process's working directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _unit_preferences import current_units
from _weather_readings import (
    HISTORY_RANGES,
    RAIN_ACCUMULATION_MEASUREMENT_ID,
    RAIN_TRAILING_WINDOW_MS,
    fetch_history,
    rain_trailing_totals,
)


def main():
    """Handle one CGI invocation of this endpoint end to end.

    Loads config, parses the query string, resolves the device EUI (falling
    back to config.ini when the caller omits it), delegates to
    `_weather_readings.fetch_history` for the actual data/unit-conversion
    work, and writes the HTTP response — either the successful JSON payload,
    a structured error for a known `common.ApiError`, or a generic 500 for
    anything unexpected. Takes no arguments and returns nothing; all
    input/output happens through the CGI environment (`common.get_query_params`)
    and stdout (`common.respond_json`).
    """
    try:
        config = common.load_config()
        params = common.get_query_params()
        # Required by SenseCAP; falls back to config.ini's `device_eui`
        # when the caller doesn't supply one explicitly.
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])
        # Which SenseCAP sensor measurement to chart; no default — the
        # frontend always supplies this when opening a history chart.
        measurement_id = common.require_param(params, "measurement_id")
        # Preset lookback window for the chart; must be one of "24h", "7d",
        # "30d" (validated/interpreted inside `fetch_history`).
        range_key = common.require_param(params, "range")

        # Honors whatever units the visitor last picked on current_weather.py
        # (a browser cookie — see _unit_preferences.py), so the chart's
        # y-axis matches the tile it was opened from with no JS-side
        # conversion needed — renderChart() just plots whatever `unit` this
        # response reports.
        # Rain Accumulation can't be charted as the series SenseCAP reports
        # (a total since the station was last reset, which only ever climbs).
        # Each point becomes the rain that fell in the 24 hours ending at
        # that point — which needs a further 24 hours of history behind the
        # charted window, since the leftmost plotted point has a full window
        # behind it too. Every other measurement is already a level, and
        # passes through untouched.
        is_rain = measurement_id == RAIN_ACCUMULATION_MEASUREMENT_ID
        lead_in_ms = RAIN_TRAILING_WINDOW_MS if is_rain else 0
        result = fetch_history(
            config, device_eui, measurement_id, range_key, current_units(), lead_in_ms=lead_in_ms
        )
        if is_rain:
            span_ms, _ = HISTORY_RANGES[range_key]
            result = rain_trailing_totals(
                result, display_start_ms=round(time.time() * 1000) - span_ms
            )
        common.respond_json(200, result)
    except common.ApiError as exc:
        # A known, well-formed failure (bad params, SenseCAP error
        # response, etc.) — surface its status/message as-is.
        common.respond_json(exc.status, {"error": exc.message})
    except Exception as exc:  # pragma: no cover - defensive fallback
        # Anything unforeseen: don't crash the CGI process silently, report
        # a generic 500 with the exception text for debugging.
        common.respond_json(500, {"error": f"Unexpected error: {exc}"})


if __name__ == "__main__":
    # Entry point when Apache/mod_cgi executes this file directly.
    main()
