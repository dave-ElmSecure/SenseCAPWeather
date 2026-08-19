"""Tests for apache/cgi-bin/aggregate_chart_points.py.

Covers build_request()'s mapping of query params to a SenseCAP
aggregate_chart_points request, and one end-to-end run through
`_common.run()` confirming the endpoint responds with SenseCAP's body
verbatim (an uncached passthrough, unlike view_latest_telemetry_data).
"""
import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import aggregate_chart_points as endpoint


class BuildRequestTests(unittest.TestCase):
    """Unit tests for aggregate_chart_points.build_request()."""

    def test_endpoint_name(self):
        """build_request() must target the "aggregate_chart_points" SenseCAP endpoint."""
        name, _ = endpoint.build_request({"device_eui": "X"}, {"device_eui": None})
        self.assertEqual(name, "aggregate_chart_points")

    def test_interval_param_forwarded(self):
        """An explicit `interval` query param must be forwarded into the SenseCAP query unchanged."""
        _, query = endpoint.build_request({"device_eui": "X", "interval": "60"}, {"device_eui": None})
        self.assertEqual(query["interval"], "60")

    def test_missing_device_eui_raises_400(self):
        """With no `device_eui` in params or config, build_request() must raise ApiError (400)."""
        with self.assertRaises(common.ApiError):
            endpoint.build_request({}, {"device_eui": None})


class EndToEndTests(unittest.TestCase):
    """Full request/response tests driving the endpoint through `common.run()`."""

    def test_successful_run(self):
        """A successful SenseCAP call must yield a 200 response with SenseCAP's JSON body passed through unchanged."""
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, b'{"code": "0"}')), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(lambda: common.run(endpoint.build_request))
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(body, b'{"code": "0"}')


if __name__ == "__main__":
    unittest.main()
