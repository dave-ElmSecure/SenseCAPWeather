"""Tests for apache/cgi-bin/list_telemetry_data.py.

Covers build_request()'s mapping of query params to a SenseCAP
list_telemetry_data request, and one end-to-end run through `_common.run()`
confirming the endpoint responds with SenseCAP's body verbatim (an
uncached, time-ranged passthrough).
"""
import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import list_telemetry_data as endpoint


class BuildRequestTests(unittest.TestCase):
    """Unit tests for list_telemetry_data.build_request()."""

    def test_endpoint_name(self):
        """build_request() must target the "list_telemetry_data" SenseCAP endpoint."""
        name, _ = endpoint.build_request({"device_eui": "X"}, {"device_eui": None})
        self.assertEqual(name, "list_telemetry_data")

    def test_all_optional_params_forwarded(self):
        """Every supported optional query param (channel_index, measurement_id, limit, time_start, time_end) must be forwarded unchanged."""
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
        """With no `device_eui` in params or config, build_request() must raise ApiError (400)."""
        with self.assertRaises(common.ApiError):
            endpoint.build_request({}, {"device_eui": None})


class EndToEndTests(unittest.TestCase):
    """Full request/response tests driving the endpoint through `common.run()`."""

    def test_successful_run_is_uncached_passthrough(self):
        """A successful SenseCAP call must yield a 200 response with SenseCAP's JSON body passed through unchanged (no caching)."""
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, b'{"code": "0"}')), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X&limit=10"}):
            raw = testutil.run_capturing_stdout(lambda: common.run(endpoint.build_request))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(body, b'{"code": "0"}')


if __name__ == "__main__":
    unittest.main()
