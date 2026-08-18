import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import view_latest_telemetry_data as endpoint


class BuildRequestTests(unittest.TestCase):
    def test_uses_query_device_eui_over_config_default(self):
        name, query = endpoint.build_request({"device_eui": "FROM-QUERY"}, {"device_eui": "FROM-CONFIG"})
        self.assertEqual(name, "view_latest_telemetry_data")
        self.assertEqual(query["device_eui"], "FROM-QUERY")

    def test_falls_back_to_config_device_eui(self):
        _, query = endpoint.build_request({}, {"device_eui": "FROM-CONFIG"})
        self.assertEqual(query["device_eui"], "FROM-CONFIG")

    def test_missing_device_eui_everywhere_raises_400(self):
        with self.assertRaises(common.ApiError) as ctx:
            endpoint.build_request({}, {"device_eui": None})
        self.assertEqual(ctx.exception.status, 400)

    def test_optional_params_pass_through(self):
        _, query = endpoint.build_request(
            {"device_eui": "X", "channel_index": "1", "measurement_id": "4097"}, {"device_eui": None}
        )
        self.assertEqual(query["channel_index"], "1")
        self.assertEqual(query["measurement_id"], "4097")

    def test_optional_params_default_to_none(self):
        _, query = endpoint.build_request({"device_eui": "X"}, {"device_eui": None})
        self.assertIsNone(query["channel_index"])
        self.assertIsNone(query["measurement_id"])


class EndToEndTests(unittest.TestCase):
    def test_successful_run_returns_sensecap_body_verbatim(self):
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, b'{"code": "0"}')), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(lambda: common.run(endpoint.build_request, fetch=common.fetch_sensecap_cached))
        status_line, headers, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(body, b'{"code": "0"}')

    def test_missing_device_eui_returns_400_json_error(self):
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
