"""Tests for apache/cgi-bin/weather_history.py.

Covers main()'s param validation (missing measurement_id/range, invalid
range), a successful run's unit-converted output, upstream SenseCAP failure
status propagation, and the Rain Accumulation ("4213") special case: a 24h
lead-in fetch re-expressed as trailing-window totals.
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

    def test_rain_accumulation_returns_trailing_window_totals(self):
        """A "4213" request must fetch a 24h lead-in beyond the range and respond with trailing-window totals, not SenseCAP's raw since-reset counter."""
        import time as time_module

        now_ms = round(time_module.time() * 1000)
        hour_ms = 3600 * 1000
        # Five readings 12 hours apart, the newest at "now", with the
        # accumulator climbing 1 mm between each — so every 24-hour window
        # holds 2 mm. Deliberately offset an hour inside the 24h boundary
        # rather than sitting exactly on it: the endpoint computes its own
        # "now" a moment after this one, and a reading placed exactly at the
        # boundary would fall in or out of the charted window depending on
        # that sub-millisecond difference.
        raw = {
            "label": "Rain (Last 24h)",
            "unit": "mm",
            "points": [[now_ms - (47 - 12 * i) * hour_ms, float(i)] for i in range(5)],
        }
        captured = {}

        def fake_fetch_history(config, device_eui, measurement_id, range_key, units, lead_in_ms=0):
            captured["lead_in_ms"] = lead_in_ms
            return raw

        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.object(endpoint, "fetch_history", side_effect=fake_fetch_history), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X&measurement_id=4213&range=24h"}):
            raw_response = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, response_body = testutil.split_response(raw_response)
        self.assertEqual(status_line, "Status: 200 OK")
        # The extra 24 hours of lead-in were requested...
        self.assertEqual(captured["lead_in_ms"], endpoint.RAIN_TRAILING_WINDOW_MS)
        payload = json.loads(response_body)
        # ...and then dropped: only the charted 24h window comes back, with
        # each point reporting its own trailing-24h total rather than the raw
        # 0/1/2/3/4 accumulator values.
        self.assertEqual([value for _, value in payload["points"]], [2.0, 2.0, 2.0])

    def test_non_rain_measurement_is_not_transformed(self):
        """Every measurement other than "4213" must pass through with no lead-in and no trailing-window transform."""
        captured = {}

        def fake_fetch_history(config, device_eui, measurement_id, range_key, units, lead_in_ms=0):
            captured["lead_in_ms"] = lead_in_ms
            return {"label": "Air Temperature", "unit": "°F", "points": [[1000, 32.0], [2000, 50.0]]}

        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch.object(endpoint, "fetch_history", side_effect=fake_fetch_history), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X&measurement_id=4097&range=24h"}):
            raw_response = testutil.run_capturing_stdout(endpoint.main)
        _, _, response_body = testutil.split_response(raw_response)
        self.assertEqual(captured["lead_in_ms"], 0)
        self.assertEqual(json.loads(response_body)["points"], [[1000, 32.0], [2000, 50.0]])


if __name__ == "__main__":
    unittest.main()
