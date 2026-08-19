"""Tests for apache/cgi-bin/_common.py.

Covers load_config()'s parsing/validation/defaults, the query-param
helpers (require_param/require_param_or_default/optional_param),
fetch_sensecap()'s request construction and error handling,
fetch_sensecap_cached()'s cache-bypass/hit/miss/no-cache-on-failure
behavior, _latest_reading_time_ms()/parse_iso_to_epoch_ms()'s timestamp
parsing, the respond*() output helpers, and run()'s end-to-end
success/error/exception dispatch.
"""
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common


class LoadConfigTests(unittest.TestCase):
    """Unit tests for _common.load_config()."""

    def _write_ini(self, contents):
        """Write `contents` to a fresh temporary config.ini file and return its path."""
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "config.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def test_missing_file_raises_500(self):
        """A CONFIG_PATH pointing at a nonexistent file must raise ApiError with status 500."""
        with mock.patch.object(common, "CONFIG_PATH", "/nonexistent/config.ini"):
            with self.assertRaises(common.ApiError) as ctx:
                common.load_config()
        self.assertEqual(ctx.exception.status, 500)

    def test_missing_sensecap_section_raises_500(self):
        """A config.ini with no [sensecap] section must raise ApiError naming the missing section."""
        path = self._write_ini("[other]\nkey = value\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            with self.assertRaises(common.ApiError) as ctx:
                common.load_config()
        self.assertIn("[sensecap]", ctx.exception.message)

    def test_missing_required_key_raises_500(self):
        """A [sensecap] section missing `api_key` must raise ApiError."""
        path = self._write_ini("[sensecap]\napi_id = x\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            with self.assertRaises(common.ApiError):
                common.load_config()

    def test_happy_path_returns_expected_keys(self):
        """A complete, valid config.ini must parse into the expected dict of settings."""
        path = self._write_ini(
            "[sensecap]\napi_id = myid\napi_key = mykey\ndevice_eui = EUI123\n"
            "[display]\ntimezone = America/Los_Angeles\n"
        )
        with mock.patch.object(common, "CONFIG_PATH", path):
            cfg = common.load_config()
        self.assertEqual(cfg["api_id"], "myid")
        self.assertEqual(cfg["api_key"], "mykey")
        self.assertEqual(cfg["device_eui"], "EUI123")
        self.assertEqual(cfg["timezone"], "America/Los_Angeles")
        self.assertEqual(cfg["host"], common.DEFAULT_HOST)

    def test_timezone_defaults_to_utc(self):
        """With no [display] section, `timezone` must default to "UTC"."""
        path = self._write_ini("[sensecap]\napi_id = x\napi_key = y\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            cfg = common.load_config()
        self.assertEqual(cfg["timezone"], "UTC")

    def test_device_eui_optional_and_none_when_unset(self):
        """With no `device_eui` key, the returned config's `device_eui` must be None."""
        path = self._write_ini("[sensecap]\napi_id = x\napi_key = y\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            cfg = common.load_config()
        self.assertIsNone(cfg["device_eui"])

    def test_host_trailing_slash_is_stripped(self):
        """A configured `host` with a trailing slash must have it stripped."""
        path = self._write_ini("[sensecap]\napi_id = x\napi_key = y\nhost = https://example.com/api/\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            cfg = common.load_config()
        self.assertEqual(cfg["host"], "https://example.com/api")


class QueryParamTests(unittest.TestCase):
    """Unit tests for _common's query-param helper functions."""

    def test_get_query_params_reads_first_value(self):
        """A repeated query param must keep only its first value in the parsed dict."""
        with mock.patch.dict(os.environ, {"QUERY_STRING": "a=1&a=2&b=x"}):
            params = common.get_query_params()
        self.assertEqual(params, {"a": "1", "b": "x"})

    def test_get_query_params_empty_when_unset(self):
        """With no QUERY_STRING environment variable, parsing must return an empty dict."""
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(common.get_query_params(), {})

    def test_get_query_params_keeps_blank_values(self):
        """A param present but blank (e.g. "a=") must parse as an empty string, not be dropped."""
        with mock.patch.dict(os.environ, {"QUERY_STRING": "a="}):
            self.assertEqual(common.get_query_params(), {"a": ""})

    def test_require_param_present(self):
        """A present, truthy param must be returned as-is."""
        self.assertEqual(common.require_param({"a": "1"}, "a"), "1")

    def test_require_param_missing_raises_400(self):
        """A missing param must raise ApiError with status 400."""
        with self.assertRaises(common.ApiError) as ctx:
            common.require_param({}, "a")
        self.assertEqual(ctx.exception.status, 400)

    def test_require_param_or_default_uses_query_value(self):
        """A present query value must take priority over the supplied default."""
        self.assertEqual(common.require_param_or_default({"a": "1"}, "a", "fallback"), "1")

    def test_require_param_or_default_uses_default(self):
        """A missing query value must fall back to the supplied default."""
        self.assertEqual(common.require_param_or_default({}, "a", "fallback"), "fallback")

    def test_require_param_or_default_raises_when_both_missing(self):
        """A missing query value with a falsy default must raise ApiError."""
        with self.assertRaises(common.ApiError):
            common.require_param_or_default({}, "a", None)

    def test_optional_param_returns_none_when_absent(self):
        """A missing optional param must return None rather than raising."""
        self.assertIsNone(common.optional_param({}, "a"))


class FetchSensecapTests(unittest.TestCase):
    """Unit tests for _common.fetch_sensecap()."""

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_successful_fetch_returns_status_and_body(self):
        """A successful request must return the response's status and raw body bytes."""
        with mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, b'{"ok": true}')):
            status, body = common.fetch_sensecap("view_latest_telemetry_data", {"device_eui": "X"}, self._config())
        self.assertEqual(status, 200)
        self.assertEqual(body, b'{"ok": true}')

    def test_none_query_values_are_dropped(self):
        """A None-valued query parameter must be omitted from the request URL entirely."""
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["url"] = request.full_url
            return testutil.fake_urlopen(200, b"{}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            common.fetch_sensecap("ep", {"a": "1", "b": None}, self._config())
        self.assertIn("a=1", captured["url"])
        self.assertNotIn("b=", captured["url"])

    def test_authorization_header_is_basic_auth(self):
        """Every request must carry an `Authorization: Basic ...` header built from the config credentials."""
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["auth"] = request.get_header("Authorization")
            return testutil.fake_urlopen(200, b"{}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            common.fetch_sensecap("ep", {}, self._config())
        self.assertTrue(captured["auth"].startswith("Basic "))

    def test_http_error_passes_through_status_and_body(self):
        """A SenseCAP HTTP error response must be returned as (status, body) rather than raised."""
        import urllib.error

        exc = urllib.error.HTTPError("http://x", 404, "not found", {}, None)
        exc.read = lambda: b'{"error": "not found"}'
        with mock.patch("urllib.request.urlopen", side_effect=exc):
            status, body = common.fetch_sensecap("ep", {}, self._config())
        self.assertEqual(status, 404)
        self.assertEqual(body, b'{"error": "not found"}')

    def test_timeout_raises_504(self):
        """A request timeout must raise ApiError with status 504."""
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(common.ApiError) as ctx:
                common.fetch_sensecap("ep", {}, self._config())
        self.assertEqual(ctx.exception.status, 504)

    def test_url_error_raises_502(self):
        """An unreachable host must raise ApiError with status 502."""
        import urllib.error

        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaises(common.ApiError) as ctx:
                common.fetch_sensecap("ep", {}, self._config())
        self.assertEqual(ctx.exception.status, 502)


class FetchSensecapCachedTests(unittest.TestCase):
    """Unit tests for _common.fetch_sensecap_cached()."""

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_non_latest_telemetry_endpoint_bypasses_cache_entirely(self):
        """A non-view_latest_telemetry_data endpoint must skip the cache entirely and always fetch live."""
        with mock.patch.object(common, "fetch_sensecap", return_value=(200, b"{}")) as fetch, \
             mock.patch.object(common.cache, "read") as cache_read:
            common.fetch_sensecap_cached("list_telemetry_data", {}, self._config())
        fetch.assert_called_once()
        cache_read.assert_not_called()

    def test_cache_hit_skips_network_fetch(self):
        """A fresh cache entry must be returned directly, without calling `fetch_sensecap`."""
        with mock.patch.object(common.cache, "read", return_value=(200, b"cached")), \
             mock.patch.object(common, "fetch_sensecap") as fetch:
            status, body = common.fetch_sensecap_cached("view_latest_telemetry_data", {}, self._config())
        self.assertEqual((status, body), (200, b"cached"))
        fetch.assert_not_called()

    def test_cache_miss_fetches_and_writes_using_reading_timestamp(self):
        """A cache miss must fetch live and write the result back to the cache, keyed by the reading's own timestamp (not fetch time)."""
        body = b'{"data": [{"points": [{"time": "2024-01-01T00:00:00Z"}]}]}'
        with mock.patch.object(common.cache, "read", return_value=None), \
             mock.patch.object(common, "fetch_sensecap", return_value=(200, body)), \
             mock.patch.object(common.cache, "write") as cache_write:
            common.fetch_sensecap_cached("view_latest_telemetry_data", {}, self._config())
        cache_write.assert_called_once()
        args = cache_write.call_args[0]
        # (endpoint, query, status, body, freshness_ms, max_age_ms)
        self.assertEqual(args[4], common._latest_reading_time_ms({"data": [{"points": [{"time": "2024-01-01T00:00:00Z"}]}]}))
        self.assertEqual(args[5], common.LATEST_TELEMETRY_CACHE_MS)

    def test_non_200_response_is_not_cached(self):
        """A non-200 SenseCAP response must be returned as-is but never written to the cache."""
        with mock.patch.object(common.cache, "read", return_value=None), \
             mock.patch.object(common, "fetch_sensecap", return_value=(502, b"error")), \
             mock.patch.object(common.cache, "write") as cache_write:
            status, body = common.fetch_sensecap_cached("view_latest_telemetry_data", {}, self._config())
        self.assertEqual(status, 502)
        cache_write.assert_not_called()

    def test_unparseable_body_writes_with_no_freshness(self):
        """A 200 response whose body isn't valid JSON must still attempt a cache write, but with freshness_ms=None (which _cache.write then skips)."""
        with mock.patch.object(common.cache, "read", return_value=None), \
             mock.patch.object(common, "fetch_sensecap", return_value=(200, b"not json")), \
             mock.patch.object(common.cache, "write") as cache_write:
            common.fetch_sensecap_cached("view_latest_telemetry_data", {}, self._config())
        self.assertIsNone(cache_write.call_args[0][4])


class LatestReadingTimeMsTests(unittest.TestCase):
    """Unit tests for _common._latest_reading_time_ms()."""

    def test_finds_max_across_channels(self):
        """The newest point timestamp across all channels must be returned, not just the first channel's."""
        payload = {
            "data": [
                {"points": [{"time": "2024-01-01T00:00:00Z"}]},
                {"points": [{"time": "2024-06-01T00:00:00Z"}, {"time": "2024-03-01T00:00:00Z"}]},
            ]
        }
        expected = common.parse_iso_to_epoch_ms("2024-06-01T00:00:00Z")
        self.assertEqual(common._latest_reading_time_ms(payload), expected)

    def test_empty_data_returns_none(self):
        """A payload with no data (or an empty data list) must return None."""
        self.assertIsNone(common._latest_reading_time_ms({}))
        self.assertIsNone(common._latest_reading_time_ms({"data": []}))


class ParseIsoToEpochMsTests(unittest.TestCase):
    """Unit tests for _common.parse_iso_to_epoch_ms()."""

    def test_parses_z_suffix(self):
        """A "Z"-suffixed ISO timestamp must parse to an int epoch-millisecond value."""
        self.assertIsInstance(common.parse_iso_to_epoch_ms("2024-01-01T00:00:00Z"), int)

    def test_none_or_garbage_returns_none(self):
        """None or an unparseable string must return None rather than raising."""
        self.assertIsNone(common.parse_iso_to_epoch_ms(None))
        self.assertIsNone(common.parse_iso_to_epoch_ms("not a date"))


class RespondTests(unittest.TestCase):
    """Unit tests for _common's respond()/respond_json()/respond_html()."""

    def test_respond_writes_status_header_and_body(self):
        """respond() must write the CGI status header, a JSON content type, and the given body bytes verbatim."""
        raw = testutil.run_capturing_stdout(lambda: common.respond(200, b'{"a": 1}'))
        status_line, headers, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(body, b'{"a": 1}')

    def test_respond_unknown_status_has_blank_text(self):
        """A status code with no entry in STATUS_TEXT must render with a blank (not missing) reason phrase."""
        raw = testutil.run_capturing_stdout(lambda: common.respond(499, b""))
        status_line, _, _ = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 499 ")

    def test_respond_json_serializes_payload(self):
        """respond_json() must JSON-encode its payload before writing it as the body."""
        raw = testutil.run_capturing_stdout(lambda: common.respond_json(400, {"error": "bad"}))
        _, _, body = testutil.split_response(raw)
        self.assertEqual(body, b'{"error": "bad"}')

    def test_respond_html_sets_html_content_type(self):
        """respond_html() must set an HTML content type and write the given string body verbatim."""
        raw = testutil.run_capturing_stdout(lambda: common.respond_html(200, "<p>hi</p>"))
        _, headers, body = testutil.split_response(raw)
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(body, b"<p>hi</p>")


class RunTests(unittest.TestCase):
    """Unit tests for _common.run()."""

    def test_happy_path_calls_fetch_and_responds(self):
        """A successful run must call `build_request`, then `fetch` with its result, and respond with that fetch's status/body."""
        def build_request(params, config):
            return "view_latest_telemetry_data", {"device_eui": params.get("device_eui")}

        fetch = mock.Mock(return_value=(200, b'{"ok": true}'))
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(lambda: common.run(build_request, fetch=fetch))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(body, b'{"ok": true}')
        fetch.assert_called_once_with("view_latest_telemetry_data", {"device_eui": "X"}, mock.ANY)

    def test_api_error_from_build_request_is_reported_as_json(self):
        """An ApiError raised by `build_request` must be reported as a JSON error body with that error's status."""
        def build_request(params, config):
            raise common.ApiError(400, "missing device_eui")

        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(lambda: common.run(build_request))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 400 Bad Request")
        self.assertEqual(body, b'{"error": "missing device_eui"}')

    def test_unexpected_exception_is_reported_as_500(self):
        """Any non-ApiError exception must be caught and reported as a generic 500 with the exception text."""
        def build_request(params, config):
            raise RuntimeError("boom")

        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(lambda: common.run(build_request))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 500 Internal Server Error")
        self.assertIn(b"boom", body)

    def test_config_error_short_circuits_before_fetch(self):
        """A config-load failure must short-circuit before `build_request` is ever called."""
        def build_request(params, config):  # pragma: no cover - should not be reached
            raise AssertionError("build_request should not be called when config fails to load")

        with mock.patch.object(common, "load_config", side_effect=common.ApiError(500, "no config")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(lambda: common.run(build_request))
        status_line, _, _ = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 500 Internal Server Error")


if __name__ == "__main__":
    unittest.main()
