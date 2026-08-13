#!/usr/bin/env python3
"""Shared helpers for the WeatherStation SenseCAP proxy CGI scripts.

Each endpoint script (e.g. view_latest_telemetry_data.py) parses the
incoming query string, builds the upstream SenseCAP request, and calls
`run()` here to execute it with consistent auth, error handling, and
JSON output.
"""
import base64
import configparser
import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

import _cache as cache

CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "config.ini"
)

DEFAULT_HOST = "https://sensecap.seeed.cc/openapi"

# SenseCAP's "latest telemetry" data only updates on this cadence — see
# fetch_sensecap_cached().
LATEST_TELEMETRY_CACHE_MS = 5 * 60 * 1000

STATUS_TEXT = {
    200: "OK",
    400: "Bad Request",
    500: "Internal Server Error",
    502: "Bad Gateway",
    504: "Gateway Timeout",
}


class ApiError(Exception):
    """Raised to short-circuit a request with a specific HTTP status + message."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def load_config():
    parser = configparser.ConfigParser()
    if not parser.read(CONFIG_PATH):
        raise ApiError(
            500,
            "Missing config file. Copy apache/config/config.ini.example to "
            "apache/config/config.ini and fill in your SenseCAP credentials.",
        )
    if "sensecap" not in parser:
        raise ApiError(500, "config.ini is missing the [sensecap] section")
    section = parser["sensecap"]
    try:
        return {
            "host": section.get("host", DEFAULT_HOST).rstrip("/"),
            "api_id": section["api_id"],
            "api_key": section["api_key"],
            # Optional: used as a fallback when a request doesn't pass device_eui.
            "device_eui": section.get("device_eui") or None,
            # Optional: IANA tz name (e.g. America/Los_Angeles) used to display
            # times locally. Defaults to UTC when unset.
            "timezone": parser.get("display", "timezone", fallback="UTC"),
            # Optional: station coordinates, used only for the NWS forecast
            # (SenseCAP has no forecast API / no location data of its own).
            "latitude": _parse_float(parser.get("location", "latitude", fallback=None)),
            "longitude": _parse_float(parser.get("location", "longitude", fallback=None)),
        }
    except KeyError as exc:
        raise ApiError(500, f"config.ini is missing required key: {exc}") from exc


def _parse_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_query_params():
    """Returns query string params as {name: first_value}."""
    parsed = urllib.parse.parse_qs(os.environ.get("QUERY_STRING", ""), keep_blank_values=True)
    return {name: values[0] for name, values in parsed.items()}


def require_param(params, name):
    value = params.get(name)
    if not value:
        raise ApiError(400, f"Missing required parameter: {name}")
    return value


def require_param_or_default(params, name, default):
    """Like require_param, but falls back to `default` (e.g. from config.ini)
    when the query string doesn't supply the value."""
    value = params.get(name) or default
    if not value:
        raise ApiError(400, f"Missing required parameter: {name}")
    return value


def optional_param(params, name):
    return params.get(name)


def fetch_sensecap(endpoint, query, config):
    """GETs `endpoint` on the configured SenseCAP host with Basic auth.

    `query` values that are None are dropped so optional params are only
    forwarded when the caller actually supplied them.
    """
    clean_query = {k: v for k, v in query.items() if v is not None}
    url = f"{config['host']}/{endpoint}?{urllib.parse.urlencode(clean_query)}"

    request = urllib.request.Request(url)
    credentials = f"{config['api_id']}:{config['api_key']}".encode("utf-8")
    request.add_header("Authorization", "Basic " + base64.b64encode(credentials).decode("ascii"))

    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        # SenseCAP returned a non-2xx response; pass its body through as-is.
        return exc.code, exc.read()
    except TimeoutError as exc:
        raise ApiError(504, "Timed out waiting for the SenseCAP API") from exc
    except urllib.error.URLError as exc:
        raise ApiError(502, f"Could not reach the SenseCAP API: {exc.reason}") from exc


def parse_iso_to_epoch_ms(iso_time):
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None
    return round(dt.timestamp() * 1000)


def _latest_reading_time_ms(payload):
    """Newest point timestamp in a view_latest_telemetry_data response body
    ({"data": [{"points": [{"time": iso_string}, ...]}, ...]})."""
    latest = None
    for channel in payload.get("data") or []:
        for point in channel.get("points") or []:
            ms = parse_iso_to_epoch_ms(point.get("time"))
            if ms is not None and (latest is None or ms > latest):
                latest = ms
    return latest


def fetch_sensecap_cached(endpoint, query, config):
    """Like fetch_sensecap, but for view_latest_telemetry_data specifically:
    reuses a cached response as long as its own reading timestamp is still
    under 5 minutes old, since SenseCAP only refreshes that data on that
    cadence — a live re-fetch before then would just return the same
    reading. Any other endpoint is passed straight through, uncached (a
    time-ranged historical query doesn't have a single "the data" timestamp
    to judge staleness by the same way).
    """
    if endpoint != "view_latest_telemetry_data":
        return fetch_sensecap(endpoint, query, config)

    cached = cache.read(endpoint, query)
    if cached is not None:
        return cached

    status, body = fetch_sensecap(endpoint, query, config)
    if status == 200:
        try:
            data_time_ms = _latest_reading_time_ms(json.loads(body))
        except (ValueError, TypeError):
            data_time_ms = None
        cache.write(endpoint, query, status, body, data_time_ms, LATEST_TELEMETRY_CACHE_MS)
    return status, body


def respond(status, body_bytes):
    status_text = STATUS_TEXT.get(status, "")
    header = f"Status: {status} {status_text}\r\nContent-Type: application/json\r\n\r\n"
    sys.stdout.buffer.write(header.encode("utf-8"))
    sys.stdout.buffer.write(body_bytes)
    sys.stdout.buffer.flush()


def respond_json(status, payload):
    respond(status, json.dumps(payload).encode("utf-8"))


def respond_html(status, html_str):
    status_text = STATUS_TEXT.get(status, "")
    header = f"Status: {status} {status_text}\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
    sys.stdout.buffer.write(header.encode("utf-8"))
    sys.stdout.buffer.write(html_str.encode("utf-8"))
    sys.stdout.buffer.flush()


def run(build_request, fetch=fetch_sensecap):
    """build_request(params, config) -> (endpoint_name, query_dict). Handles the rest.

    `fetch` defaults to the plain (uncached) SenseCAP call; pass
    `fetch_sensecap_cached` for an endpoint that should reuse a fresh cached
    response instead of always hitting SenseCAP live.
    """
    try:
        config = load_config()
        params = get_query_params()
        endpoint, query = build_request(params, config)
        status, body = fetch(endpoint, query, config)
        respond(status, body)
    except ApiError as exc:
        respond_json(exc.status, {"error": exc.message})
    except Exception as exc:  # pragma: no cover - defensive fallback
        respond_json(500, {"error": f"Unexpected error: {exc}"})
