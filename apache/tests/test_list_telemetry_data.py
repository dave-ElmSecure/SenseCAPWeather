import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import list_telemetry_data as endpoint


class BuildRequestTests(unittest.TestCase):
    def test_endpoint_name(self):
        name, _ = endpoint.build_request({"device_eui": "X"}, {"device_eui": None})
        self.assertEqual(name, "list_telemetry_data")

    def test_all_optional_params_forwarded(self):
        params = {
            "device_eui": "X",
            "channel_index": "1",
            "measurement_id": "4097",
            "limit": "50",
            "time_start": "1000",
            "time_end": "2000",
        }
        _, query = endpoint.build_request(params, {"device_eui": None})
        self.assertEqual(query["limit"], "50")
        self.assertEqual(query["time_start"], "1000")
        self.assertEqual(query["time_end"], "2000")

    def test_missing_device_eui_raises_400(self):
        with self.assertRaises(common.ApiError):
            endpoint.build_request({}, {"device_eui": None})


class EndToEndTests(unittest.TestCase):
    def test_successful_run_is_uncached_passthrough(self):
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, b'{"code": "0"}')), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X&limit=10"}):
            raw = testutil.run_capturing_stdout(lambda: common.run(endpoint.build_request))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(body, b'{"code": "0"}')


if __name__ == "__main__":
    unittest.main()
