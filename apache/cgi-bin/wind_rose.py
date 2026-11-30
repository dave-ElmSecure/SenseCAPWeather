#!/usr/bin/env python3
"""CGI endpoint: GET /wind_rose

Backs the Wind Rose card's 24h / 7 days / 30 days picker on
current_weather.py: returns the card's body (the rose SVG and its summary
line, or a "no readings" note) for one range, as an HTML fragment the
page swaps in. Fetches Wind Direction (4104) and Wind Speed (4105) history
from SenseCAP (see `_wind_rose.fetch_wind_rose`); uncached, like the other
history endpoints. Speeds are labelled in the visitor's unit cookie.

Query params:
    device_eui (optional if set as `device_eui` in config.ini) device identifier
    range      (required) one of: 24h, 7d, 30d
"""
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common
from _dashboard_cards import render_wind_rose_body
from _unit_preferences import current_units
from _wind_rose import fetch_wind_rose


def main():
    """Handle one CGI invocation end to end.

    Loads config, reads `device_eui`/`range`, fetches and bins that range,
    and writes the card body as HTML — or, on failure, a short HTML note
    with the error's status (400 for a bad range, 502 for SenseCAP, 500
    otherwise). Takes no arguments and returns nothing; all input/output is
    through the CGI environment and stdout.
    """
    try:
        config = common.load_config()
        params = common.get_query_params()
        device_eui = common.require_param_or_default(params, "device_eui", config["device_eui"])
        range_key = common.require_param(params, "range")
        rose = fetch_wind_rose(config, device_eui, range_key)
        common.respond_html(200, render_wind_rose_body(rose, current_units(), range_key))
    except common.ApiError as exc:
        common.respond_html(exc.status, f'<p class="card-note">{html.escape(exc.message)}</p>')
    except Exception as exc:  # pragma: no cover - defensive fallback
        common.respond_html(500, f'<p class="card-note">Unexpected error: {html.escape(str(exc))}</p>')


if __name__ == "__main__":
    # Entry point when Apache/mod_cgi executes this file directly.
    main()
