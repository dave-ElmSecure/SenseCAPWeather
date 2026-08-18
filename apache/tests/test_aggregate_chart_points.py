import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import aggregate_chart_points as endpoint


class BuildRequestTests(unittest.TestCase):
    def test_endpoint_name(self):
        name, _ = endpoint.build_request({"device_eui": "X"}, {"device_eui": None})
        self.assertEqual(name, "aggregate_chart_points")

    def test_interval_param_forwarded(self):
        _, query = endpoint.build_request({"device_eui": "X", "interval": "60"}, {"device_eui": None})
        self.assertEqual(query["interval"], "60")

    def test_missing_device_eui_raises_400(self):
        with self.assertRaises(common.ApiError):
            endpoint.build_request({}, {"device_eui": None})


class EndToEndTests(unittest.TestCase):
    def test_successful_run(self):
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, b'{"code": "0"}')), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(lambda: common.run(endpoint.build_request))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(body, b'{"code": "0"}')


if __name__ == "__main__":
    unittest.main()
