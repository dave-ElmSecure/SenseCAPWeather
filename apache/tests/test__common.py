import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common


class LoadConfigTests(unittest.TestCase):
    def _write_ini(self, contents):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "config.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def test_missing_file_raises_500(self):
        with mock.patch.object(common, "CONFIG_PATH", "/nonexistent/config.ini"):
            with self.assertRaises(common.ApiError) as ctx:
                common.load_config()
        self.assertEqual(ctx.exception.status, 500)

    def test_missing_sensecap_section_raises_500(self):
        path = self._write_ini("[other]\nkey = value\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            with self.assertRaises(common.ApiError) as ctx:
                common.load_config()
        self.assertIn("[sensecap]", ctx.exception.message)

    def test_missing_required_key_raises_500(self):
        path = self._write_ini("[sensecap]\napi_id = x\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            with self.assertRaises(common.ApiError):
                common.load_config()

    def test_happy_path_returns_expected_keys(self):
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
        path = self._write_ini("[sensecap]\napi_id = x\napi_key = y\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            cfg = common.load_config()
        self.assertEqual(cfg["timezone"], "UTC")

    def test_device_eui_optional_and_none_when_unset(self):
        path = self._write_ini("[sensecap]\napi_id = x\napi_key = y\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            cfg = common.load_config()
        self.assertIsNone(cfg["device_eui"])

    def test_host_trailing_slash_is_stripped(self):
        path = self._write_ini("[sensecap]\napi_id = x\napi_key = y\nhost = https://example.com/api/\n")
        with mock.patch.object(common, "CONFIG_PATH", path):
            cfg = common.load_config()
        self.assertEqual(cfg["host"], "https://example.com/api")


class QueryParamTests(unittest.TestCase):
    def test_get_query_params_reads_first_value(self):
        with mock.patch.dict(os.environ, {"QUERY_STRING": "a=1&a=2&b=x"}):
            params = common.get_query_params()
        self.assertEqual(params, {"a": "1", "b": "x"})

    def test_get_query_params_empty_when_unset(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(common.get_query_params(), {})

    def test_get_query_params_keeps_blank_values(self):
        with mock.patch.dict(os.environ, {"QUERY_STRING": "a="}):
            self.assertEqual(common.get_query_params(), {"a": ""})

    def test_require_param_present(self):
        self.assertEqual(common.require_param({"a": "1"}, "a"), "1")

    def test_require_param_missing_raises_400(self):
        with self.assertRaises(common.ApiError) as ctx:
            common.require_param({}, "a")
        self.assertEqual(ctx.exception.status, 400)

    def test_require_param_or_default_uses_query_value(self):
        self.assertEqual(common.require_param_or_default({"a": "1"}, "a", "fallback"), "1")

    def test_require_param_or_default_uses_default(self):
        self.assertEqual(common.require_param_or_default({}, "a", "fallback"), "fallback")

    def test_require_param_or_default_raises_when_both_missing(self):
        with self.assertRaises(common.ApiError):
            common.require_param_or_default({}, "a", None)

    def test_optional_param_returns_none_when_absent(self):
        self.assertIsNone(common.optional_param({}, "a"))


class FetchSensecapTests(unittest.TestCase):
    def _config(self):
        return dict(testutil.FAKE_CONFIG)

    def test_successful_fetch_returns_status_and_body(self):
        with mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, b'{"ok": true}')):
            status, body = common.fetch_sensecap("view_latest_telemetry_data", {"device_eui": "X"}, self._config())
        self.assertEqual(status, 200)
        self.assertEqual(body, b'{"ok": true}')

    def test_none_query_values_are_dropped(self):
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["url"] = request.full_url
            return testutil.fake_urlopen(200, b"{}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            common.fetch_sensecap("ep", {"a": "1", "b": None}, self._config())
        self.assertIn("a=1", captured["url"])
        self.assertNotIn("b=", captured["url"])

    def test_authorization_header_is_basic_auth(self):
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["auth"] = request.get_header("Authorization")
            return testutil.fake_urlopen(200, b"{}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            common.fetch_sensecap("ep", {}, self._config())
        self.assertTrue(captured["auth"].startswith("Basic "))

    def test_http_error_passes_through_status_and_body(self):
        import urllib.error

        exc = urllib.error.HTTPError("http://x", 404, "not found", {}, None)
        exc.read = lambda: b'{"error": "not found"}'
        with mock.patch("urllib.request.urlopen", side_effect=exc):
            status, body = common.fetch_sensecap("ep", {}, self._config())
        self.assertEqual(status, 404)
        self.assertEqual(body, b'{"error": "not found"}')

    def test_timeout_raises_504(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(common.ApiError) as ctx:
                common.fetch_sensecap("ep", {}, self._config())
        self.assertEqual(ctx.exception.status, 504)

    def test_url_error_raises_502(self):
        import urllib.error

        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaises(common.ApiError) as ctx:
                common.fetch_sensecap("ep", {}, self._config())
        self.assertEqual(ctx.exception.status, 502)


class FetchSensecapCachedTests(unittest.TestCase):
    def _config(self):
        return dict(testutil.FAKE_CONFIG)

    def test_non_latest_telemetry_endpoint_bypasses_cache_entirely(self):
        with mock.patch.object(common, "fetch_sensecap", return_value=(200, b"{}")) as fetch, \
             mock.patch.object(common.cache, "read") as cache_read:
            common.fetch_sensecap_cached("list_telemetry_data", {}, self._config())
        fetch.assert_called_once()
        cache_read.assert_not_called()

    def test_cache_hit_skips_network_fetch(self):
        with mock.patch.object(common.cache, "read", return_value=(200, b"cached")), \
             mock.patch.object(common, "fetch_sensecap") as fetch:
            status, body = common.fetch_sensecap_cached("view_latest_telemetry_data", {}, self._config())
        self.assertEqual((status, body), (200, b"cached"))
        fetch.assert_not_called()

    def test_cache_miss_fetches_and_writes_using_reading_timestamp(self):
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
        with mock.patch.object(common.cache, "read", return_value=None), \
             mock.patch.object(common, "fetch_sensecap", return_value=(502, b"error")), \
             mock.patch.object(common.cache, "write") as cache_write:
            status, body = common.fetch_sensecap_cached("view_latest_telemetry_data", {}, self._config())
        self.assertEqual(status, 502)
        cache_write.assert_not_called()

    def test_unparseable_body_writes_with_no_freshness(self):
        with mock.patch.object(common.cache, "read", return_value=None), \
             mock.patch.object(common, "fetch_sensecap", return_value=(200, b"not json")), \
             mock.patch.object(common.cache, "write") as cache_write:
            common.fetch_sensecap_cached("view_latest_telemetry_data", {}, self._config())
        self.assertIsNone(cache_write.call_args[0][4])


class LatestReadingTimeMsTests(unittest.TestCase):
    def test_finds_max_across_channels(self):
        payload = {
            "data": [
                {"points": [{"time": "2024-01-01T00:00:00Z"}]},
                {"points": [{"time": "2024-06-01T00:00:00Z"}, {"time": "2024-03-01T00:00:00Z"}]},
            ]
        }
        expected = common.parse_iso_to_epoch_ms("2024-06-01T00:00:00Z")
        self.assertEqual(common._latest_reading_time_ms(payload), expected)

    def test_empty_data_returns_none(self):
        self.assertIsNone(common._latest_reading_time_ms({}))
        self.assertIsNone(common._latest_reading_time_ms({"data": []}))


class ParseIsoToEpochMsTests(unittest.TestCase):
    def test_parses_z_suffix(self):
        self.assertIsInstance(common.parse_iso_to_epoch_ms("2024-01-01T00:00:00Z"), int)

    def test_none_or_garbage_returns_none(self):
        self.assertIsNone(common.parse_iso_to_epoch_ms(None))
        self.assertIsNone(common.parse_iso_to_epoch_ms("not a date"))


class RespondTests(unittest.TestCase):
    def test_respond_writes_status_header_and_body(self):
        raw = testutil.run_capturing_stdout(lambda: common.respond(200, b'{"a": 1}'))
        status_line, headers, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(body, b'{"a": 1}')

    def test_respond_unknown_status_has_blank_text(self):
        raw = testutil.run_capturing_stdout(lambda: common.respond(499, b""))
        status_line, _, _ = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 499 ")

    def test_respond_json_serializes_payload(self):
        raw = testutil.run_capturing_stdout(lambda: common.respond_json(400, {"error": "bad"}))
        _, _, body = testutil.split_response(raw)
        self.assertEqual(body, b'{"error": "bad"}')

    def test_respond_html_sets_html_content_type(self):
        raw = testutil.run_capturing_stdout(lambda: common.respond_html(200, "<p>hi</p>"))
        _, headers, body = testutil.split_response(raw)
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(body, b"<p>hi</p>")


class RunTests(unittest.TestCase):
    def test_happy_path_calls_fetch_and_responds(self):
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
        def build_request(params, config):
            raise common.ApiError(400, "missing device_eui")

        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(lambda: common.run(build_request))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 400 Bad Request")
        self.assertEqual(body, b'{"error": "missing device_eui"}')

    def test_unexpected_exception_is_reported_as_500(self):
        def build_request(params, config):
            raise RuntimeError("boom")

        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(lambda: common.run(build_request))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 500 Internal Server Error")
        self.assertIn(b"boom", body)

    def test_config_error_short_circuits_before_fetch(self):
        def build_request(params, config):  # pragma: no cover - should not be reached
            raise AssertionError("build_request should not be called when config fails to load")

        with mock.patch.object(common, "load_config", side_effect=common.ApiError(500, "no config")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(lambda: common.run(build_request))
        status_line, _, _ = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 500 Internal Server Error")


if __name__ == "__main__":
    unittest.main()
