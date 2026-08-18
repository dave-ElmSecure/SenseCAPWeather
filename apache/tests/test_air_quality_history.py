import json
import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import air_quality_history as endpoint


class MainTests(unittest.TestCase):
    def test_missing_range_returns_400(self):
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, _ = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 400 Bad Request")

    def test_device_position_error_is_propagated(self):
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.object(endpoint, "get_device_position", side_effect=common.ApiError(502, "no position")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X&range=24h"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 502 Bad Gateway")
        self.assertIn(b"no position", body)

    def test_successful_run_returns_history_json(self):
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.object(endpoint, "get_device_position", return_value=(1.0, 2.0)), \
             mock.patch.object(endpoint, "get_air_quality_history", return_value={"label": "Air Quality", "unit": "AQI", "points": []}), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X&range=24h"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(json.loads(body)["label"], "Air Quality")


if __name__ == "__main__":
    unittest.main()
