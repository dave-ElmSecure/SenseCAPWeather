"""Tests for apache/cgi-bin/view_latest_telemetry_data.py.

Covers build_request()'s device_eui fallback/override behavior and optional
param passthrough, plus end-to-end runs through `_common.run()` (using the
cached fetch path) for both the success and missing-device_eui cases.
"""
import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import view_latest_telemetry_data as endpoint


class BuildRequestTests(unittest.TestCase):
    """Unit tests for view_latest_telemetry_data.build_request()."""

    def test_uses_query_device_eui_over_config_default(self):
        """A `device_eui` supplied in the query string must take priority over config.ini's default."""
        name, query = endpoint.build_request({"device_eui": "FROM-QUERY"}, {"device_eui": "FROM-CONFIG"})
        self.assertEqual(name, "view_latest_telemetry_data")
        self.assertEqual(query["device_eui"], "FROM-QUERY")

    def test_falls_back_to_config_device_eui(self):
        """With no `device_eui` in the query string, config.ini's default must be used."""
        _, query = endpoint.build_request({}, {"device_eui": "FROM-CONFIG"})
        self.assertEqual(query["device_eui"], "FROM-CONFIG")

    def test_missing_device_eui_everywhere_raises_400(self):
        """With no `device_eui` in either the query string or config, build_request() must raise ApiError with status 400."""
        with self.assertRaises(common.ApiError) as ctx:
            endpoint.build_request({}, {"device_eui": None})
        self.assertEqual(ctx.exception.status, 400)

    def test_optional_params_pass_through(self):
        """Explicit `channel_index`/`measurement_id` query params must be forwarded unchanged."""
        _, query = endpoint.build_request(
            {"device_eui": "X", "channel_index": "1", "measurement_id": "4097"}, {"device_eui": None}
        )
        self.assertEqual(query["channel_index"], "1")
        self.assertEqual(query["measurement_id"], "4097")

    def test_optional_params_default_to_none(self):
        """Omitted `channel_index`/`measurement_id` must default to None rather than being absent from the query dict."""
        _, query = endpoint.build_request({"device_eui": "X"}, {"device_eui": None})
        self.assertIsNone(query["channel_index"])
        self.assertIsNone(query["measurement_id"])


class EndToEndTests(unittest.TestCase):
    """Full request/response tests driving the endpoint through `common.run()` with the cached fetcher."""

    def test_successful_run_returns_sensecap_body_verbatim(self):
        """A successful SenseCAP call must yield a 200 JSON response with SenseCAP's body passed through unchanged."""
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, b'{"code": "0"}')), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(lambda: common.run(endpoint.build_request, fetch=common.fetch_sensecap_cached))
        status_line, headers, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(body, b'{"code": "0"}')

    def test_missing_device_eui_returns_400_json_error(self):
        """With no device_eui available anywhere, the endpoint must respond 400 with a JSON error body naming the missing param."""
        cfg = dict(testutil.FAKE_CONFIG)
        cfg["device_eui"] = None
        with mock.patch.object(common, "load_config", return_value=cfg), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(lambda: common.run(endpoint.build_request, fetch=common.fetch_sensecap_cached))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 400 Bad Request")
        self.assertIn(b"Missing required parameter", body)


if __name__ == "__main__":
    unittest.main()
