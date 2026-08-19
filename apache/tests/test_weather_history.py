"""Tests for apache/cgi-bin/weather_history.py.

Covers main()'s param validation (missing measurement_id/range, invalid
range), a successful run's unit-converted output, and upstream SenseCAP
failure status propagation.
"""
import json
import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import weather_history as endpoint


class MainTests(unittest.TestCase):
    """Unit tests for weather_history.main()."""

    def test_missing_measurement_id_returns_400(self):
        """Omitting `measurement_id` must respond 400 with a message naming the missing param."""
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "range=24h"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 400 Bad Request")
        self.assertIn(b"measurement_id", body)

    def test_missing_range_returns_400(self):
        """Omitting `range` must respond 400 with a message naming the missing param."""
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "measurement_id=4097"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 400 Bad Request")
        self.assertIn(b"range", body)

    def test_invalid_range_returns_400(self):
        """A `range` value outside {24h, 7d, 30d} must respond 400 Bad Request."""
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "measurement_id=4097&range=bogus"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, _ = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 400 Bad Request")

    def test_successful_run_returns_converted_points(self):
        """A successful fetch must respond 200 with points converted to the display unit (here: Celsius input -> °F output)."""
        body = json.dumps({"code": "0", "data": {"list": [
            [[0, "4097"]],
            [[[0, "2024-01-01T00:00:00Z"]]],
        ]}}).encode()
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X&measurement_id=4097&range=24h"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        payload = json.loads(response_body)
        self.assertEqual(payload["unit"], "°F")
        self.assertEqual(payload["points"], [[common.parse_iso_to_epoch_ms("2024-01-01T00:00:00Z"), 32.0]])

    def test_upstream_failure_status_is_propagated(self):
        """A non-200 SenseCAP response must be surfaced with that same status code."""
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(502, b"error")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X&measurement_id=4097&range=24h"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, _ = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 502 Bad Gateway")


if __name__ == "__main__":
    unittest.main()
