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

# Absolute path to config.ini, derived from this file's own location
# (apache/cgi-bin/_common.py -> apache/config/config.ini) so it resolves
# correctly regardless of the CGI process's working directory.
CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "config.ini"
)

# SenseCAP Open API base URL used when config.ini doesn't override `host`.
DEFAULT_HOST = "https://sensecap.seeed.cc/openapi"

# SenseCAP's "latest telemetry" data only updates on this cadence — see
# fetch_sensecap_cached(). Expressed in milliseconds: 5 minutes.
LATEST_TELEMETRY_CACHE_MS = 5 * 60 * 1000

# HTTP reason phrases for the status codes this codebase actually emits,
# used to build the CGI "Status:" response header. Any status not listed
# here renders with an empty reason phrase (still a valid CGI response).
STATUS_TEXT = {
    200: "OK",
    400: "Bad Request",
    500: "Internal Server Error",
    502: "Bad Gateway",
    504: "Gateway Timeout",
}


class ApiError(Exception):
    """Raised to short-circuit a request with a specific HTTP status + message.

    Every endpoint's top-level `try`/`except` catches this class specifically
    (before the generic `Exception` fallback) so that deliberate, well-formed
    failures (bad params, upstream errors) are reported with their intended
    status code and message rather than falling through to a generic 500.
    """

    def __init__(self, status, message):
        """Create an ApiError carrying the HTTP status/message to report.

        Args:
            status: HTTP status code to respond with (int, e.g. 400, 502).
            message: human-readable error message to include in the JSON
                error body.
        """
        super().__init__(message)
        # HTTP status code the CGI response should be sent with.
        self.status = status
        # Human-readable message to surface in the JSON error body.
        self.message = message


def load_config():
    """Load and validate apache/config/config.ini.

    Returns:
        A dict with keys:
            host: SenseCAP API base URL (config's `host`, or `DEFAULT_HOST`
                if unset), with any trailing slash stripped.
            api_id: SenseCAP application ID (required).
            api_key: SenseCAP API key (required).
            device_eui: fallback device EUI used when a request doesn't
                supply one explicitly, or None if config.ini doesn't set one.
            timezone: IANA timezone name (e.g. "America/Los_Angeles") used
                to display times locally; defaults to "UTC" when unset.

    Raises:
        ApiError: status 500 if config.ini is missing entirely, missing its
            `[sensecap]` section, or missing a required key (`api_id` or
            `api_key`).
    """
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
        }
    except KeyError as exc:
        raise ApiError(500, f"config.ini is missing required key: {exc}") from exc


def get_query_params():
    """Parse the CGI request's query string.

    Returns:
        Query string params as {name: first_value} — dict of parameter name
        to its first value, per Python's `urllib.parse.parse_qs` (a
        parameter repeated in the query string keeps only its first
        occurrence). Blank values (e.g. `?foo=`) are preserved rather than
        dropped, so callers can distinguish "present but empty" from
        "absent" via `params.get(...)`.
    """
    parsed = urllib.parse.parse_qs(os.environ.get("QUERY_STRING", ""), keep_blank_values=True)
    return {name: values[0] for name, values in parsed.items()}


def require_param(params, name):
    """Fetch a required query parameter, raising if it's missing or empty.

    Args:
        params: dict of parsed query parameters, as returned by
            `get_query_params()`.
        name: parameter name to look up.

    Returns:
        The parameter's value.

    Raises:
        ApiError: status 400 if `name` is absent or falsy (missing, empty
            string, etc.) in `params`.
    """
    value = params.get(name)
    if not value:
        raise ApiError(400, f"Missing required parameter: {name}")
    return value


def require_param_or_default(params, name, default):
    """Like require_param, but falls back to `default` (e.g. from config.ini)
    when the query string doesn't supply the value.

    Args:
        params: dict of parsed query parameters, as returned by
            `get_query_params()`.
        name: parameter name to look up.
        default: fallback value to use when `params` doesn't supply `name`
            (or supplies a falsy value); typically config.ini's own
            `device_eui` setting.

    Returns:
        The parameter's value, or `default` if not supplied.

    Raises:
        ApiError: status 400 if neither the query string nor `default`
            provides a truthy value.
    """
    value = params.get(name) or default
    if not value:
        raise ApiError(400, f"Missing required parameter: {name}")
    return value


def optional_param(params, name):
    """Fetch an optional query parameter.

    Args:
        params: dict of parsed query parameters, as returned by
            `get_query_params()`.
        name: parameter name to look up.

    Returns:
        The parameter's value, or None if it wasn't supplied.
    """
    return params.get(name)


def fetch_sensecap(endpoint, query, config):
    """GETs `endpoint` on the configured SenseCAP host with Basic auth.

    `query` values that are None are dropped so optional params are only
    forwarded when the caller actually supplied them.

    Args:
        endpoint: SenseCAP Device Data API path segment to call (e.g.
            "view_latest_telemetry_data").
        query: dict of query parameters to send; entries with a None value
            are omitted from the request rather than sent as empty/"None".
        config: dict of settings loaded from config.ini (`host`, `api_id`,
            `api_key` are used here).

    Returns:
        A `(status, body_bytes)` tuple with the raw HTTP status code and
        response body — returned normally (not raised) even for a SenseCAP
        HTTP error response, so the caller can pass it straight through to
        the client.

    Raises:
        ApiError: status 504 if the request times out, or 502 if the
            SenseCAP host can't be reached at all.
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
    """Parse an ISO-8601 timestamp (optionally "Z"-suffixed) to epoch milliseconds.

    Args:
        iso_time: ISO-8601 timestamp string, e.g. "2024-01-01T00:00:00Z" or
            "2024-01-01T00:00:00+00:00"; anything else (None, malformed
            string, non-string) is handled gracefully.

    Returns:
        Epoch time in whole milliseconds (int), or None if `iso_time`
        couldn't be parsed.
    """
    try:
        dt = datetime.datetime.fromisoformat(iso_time.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None
    return round(dt.timestamp() * 1000)


def _latest_reading_time_ms(payload):
    """Find the newest reading timestamp within a view_latest_telemetry_data response.

    Args:
        payload: parsed JSON body of a view_latest_telemetry_data response
            — newest point timestamp in a view_latest_telemetry_data response body
            ({"data": [{"points": [{"time": iso_string}, ...]}, ...]}).

    Returns:
        The newest point's timestamp in epoch milliseconds (int), or None
        if the payload has no parseable point timestamps at all.
    """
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

    Args:
        endpoint: SenseCAP Device Data API path segment to call.
        query: dict of query parameters to send (see `fetch_sensecap`).
        config: dict of settings loaded from config.ini.

    Returns:
        A `(status, body_bytes)` tuple, either served from the on-disk
        cache (see `_cache.py`) or freshly fetched from SenseCAP (and
        written to the cache when the fetch succeeds and a usable reading
        timestamp can be extracted).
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
    """Write a raw CGI HTTP response with a JSON content type.

    Args:
        status: HTTP status code to respond with (int); looked up in
            `STATUS_TEXT` for its reason phrase.
        body_bytes: response body to write, already encoded as bytes
            (typically JSON).

    Returns:
        None. Writes the CGI "Status:"/"Content-Type:" header block
        followed by `body_bytes` directly to stdout, then flushes.
    """
    status_text = STATUS_TEXT.get(status, "")
    header = f"Status: {status} {status_text}\r\nContent-Type: application/json\r\n\r\n"
    sys.stdout.buffer.write(header.encode("utf-8"))
    sys.stdout.buffer.write(body_bytes)
    sys.stdout.buffer.flush()


def respond_json(status, payload):
    """Write a CGI HTTP response with a JSON-encoded body.

    Args:
        status: HTTP status code to respond with (int).
        payload: any JSON-serializable Python value to encode as the
            response body.

    Returns:
        None. Delegates to `respond()` after JSON-encoding `payload`.
    """
    respond(status, json.dumps(payload).encode("utf-8"))


def respond_html(status, html_str):
    """Write a raw CGI HTTP response with an HTML content type.

    Args:
        status: HTTP status code to respond with (int); looked up in
            `STATUS_TEXT` for its reason phrase.
        html_str: complete HTML document to write as the response body.

    Returns:
        None. Writes the CGI "Status:"/"Content-Type:"/"Content-Language:"
        header block followed by the UTF-8-encoded `html_str` directly to
        stdout, then flushes. The page is in the visitor's language
        (`_i18n.language()`, from their Accept-Language header), so the
        response says so and sends `Vary: Accept-Language` to keep a cache
        from serving one visitor's language to another.
    """
    import _i18n  # here rather than at the top: only the HTML pages need it

    status_text = STATUS_TEXT.get(status, "")
    header = (
        f"Status: {status} {status_text}\r\nContent-Type: text/html; charset=utf-8\r\n"
        f"Content-Language: {_i18n.language()}\r\nVary: Accept-Language\r\n\r\n"
    )
    sys.stdout.buffer.write(header.encode("utf-8"))
    sys.stdout.buffer.write(html_str.encode("utf-8"))
    sys.stdout.buffer.flush()


def run(build_request, fetch=fetch_sensecap):
    """build_request(params, config) -> (endpoint_name, query_dict). Handles the rest.

    `fetch` defaults to the plain (uncached) SenseCAP call; pass
    `fetch_sensecap_cached` for an endpoint that should reuse a fresh cached
    response instead of always hitting SenseCAP live.

    Args:
        build_request: callable `(params, config) -> (endpoint_name, query)`
            that turns the current CGI request's query params into a
            SenseCAP endpoint name + query dict to fetch. This is where
            each endpoint script supplies its own param-mapping logic.
        fetch: callable `(endpoint, query, config) -> (status, body_bytes)`
            used to perform the actual upstream request; defaults to
            `fetch_sensecap` (always live). Pass `fetch_sensecap_cached` to
            opt an endpoint into the 5-minute latest-telemetry cache.

    Returns:
        None. Loads config, parses the query string, calls `build_request`
        and then `fetch`, and writes the resulting response — or a
        structured error response for a known `ApiError`, or a generic 500
        for anything unexpected — directly to stdout via the `respond*`
        helpers above.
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
