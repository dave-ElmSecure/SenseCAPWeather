"""Tests for daemons/poller/src/sensecap_client.py.

Covers latest_reading_time_ms()'s newest-across-channels search and
no-usable-timestamp case, _parse_iso_to_epoch_ms()'s parsing,
_build_request()'s auth/query construction, and
fetch_latest_telemetry()'s failure paths (request failure, non-200
status, invalid JSON, no usable timestamp) plus its successful result.
"""
import json
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client
import sensecap_client


class LatestReadingTimeMsTests(unittest.TestCase):
    """Unit tests for sensecap_client.latest_reading_time_ms()."""

    def test_finds_newest_across_channels(self):
        """The newest point timestamp across all channels must be returned, not just the first channel's."""
        payload = {
            "data": [
                {"points": [{"time": "2024-01-01T00:00:00.000Z"}]},
                {"points": [{"time": "2024-06-01T00:00:00.000Z"}, {"time": "2024-03-01T00:00:00.000Z"}]},
            ]
        }
        expected = sensecap_client._parse_iso_to_epoch_ms("2024-06-01T00:00:00.000Z")
        self.assertEqual(sensecap_client.latest_reading_time_ms(payload), expected)

    def test_no_usable_timestamps_returns_none(self):
        """An empty payload, or one whose only timestamp is unparseable, must return None."""
        self.assertIsNone(sensecap_client.latest_reading_time_ms({}))
        self.assertIsNone(sensecap_client.latest_reading_time_ms({"data": [{"points": [{"time": "garbage"}]}]}))


class ParseIsoToEpochMsTests(unittest.TestCase):
    """Unit tests for sensecap_client._parse_iso_to_epoch_ms()."""

    def test_parses_z_suffix(self):
        """A "Z"-suffixed ISO timestamp must parse to an int epoch-millisecond value."""
        self.assertIsInstance(sensecap_client._parse_iso_to_epoch_ms("2024-01-01T00:00:00.000Z"), int)

    def test_none_returns_none(self):
        """None must return None rather than raising."""
        self.assertIsNone(sensecap_client._parse_iso_to_epoch_ms(None))


class BuildRequestTests(unittest.TestCase):
    """Unit tests for sensecap_client._build_request()."""

    def test_includes_basic_auth_and_device_eui(self):
        """The built request must include the device_eui in its URL and a Basic-auth Authorization header."""
        config = {"host": "https://example.com/api", "api_id": "id", "api_key": "key"}
        request = sensecap_client._build_request("EUI123", config)
        self.assertIn("device_eui=EUI123", request.full_url)
        self.assertTrue(request.get_header("Authorization").startswith("Basic "))


class FetchLatestTelemetryTests(unittest.TestCase):
    """Unit tests for sensecap_client.fetch_latest_telemetry()."""

    def setUp(self):
        """Create a real DailyRotatingLogger, StatusTracker, and fake SenseCAP config for use by each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)
        self.config = {"host": "https://example.com/api", "api_id": "id", "api_key": "key", "device_eui": "EUI"}

    def test_request_failure_raises_telemetry_error(self):
        """A RequestFailed from http_client must be converted to TelemetryError."""
        with mock.patch.object(http_client, "logged_request", side_effect=http_client.RequestFailed("down")):
            with self.assertRaises(sensecap_client.TelemetryError):
                sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)

    def test_non_200_status_raises_telemetry_error(self):
        """A non-200 HTTP status must raise TelemetryError."""
        with mock.patch.object(http_client, "logged_request", return_value=(500, b"error")):
            with self.assertRaises(sensecap_client.TelemetryError):
                sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)

    def test_invalid_json_raises_telemetry_error(self):
        """A 200 response whose body isn't valid JSON must raise TelemetryError."""
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"not json")):
            with self.assertRaises(sensecap_client.TelemetryError):
                sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)

    def test_no_usable_timestamp_raises_telemetry_error(self):
        """A 200 response with valid JSON but no usable data-point timestamp must raise TelemetryError."""
        with mock.patch.object(http_client, "logged_request", return_value=(200, b'{"data": []}')):
            with self.assertRaises(sensecap_client.TelemetryError):
                sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)

    def test_successful_fetch_returns_payload_and_timestamp(self):
        """A successful fetch must return the parsed payload alongside its newest reading timestamp."""
        body = b'{"data": [{"points": [{"time": "2024-01-01T00:00:00.000Z"}]}]}'
        with mock.patch.object(http_client, "logged_request", return_value=(200, body)):
            payload, timestamp_ms = sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)
        self.assertEqual(timestamp_ms, sensecap_client._parse_iso_to_epoch_ms("2024-01-01T00:00:00.000Z"))
        self.assertEqual(payload["data"][0]["points"][0]["time"], "2024-01-01T00:00:00.000Z")


class StationStatusTests(unittest.TestCase):
    """Unit tests for sensecap_client.parse_station_status()/fetch_station_status()."""

    CONFIG = {"host": "https://example.com/api", "api_id": "id", "api_key": "key", "device_eui": "EUI"}

    def test_parses_first_device(self):
        """A normal response maps to online/battery_low/battery_percent/report_interval_minutes."""
        payload = {"code": "0", "data": [{"online_status": 1, "battery_status": 0, "battery_digit": 12,
                                          "report_frequency": 5}]}
        self.assertEqual(sensecap_client.parse_station_status(payload),
                         {"online": True, "battery_low": True, "battery_percent": 12, "report_interval_minutes": 5})

    def test_unknown_frequency_is_none(self):
        """A report_frequency of 0 or -1 means unknown."""
        payload = {"code": "0", "data": [{"online_status": 0, "battery_status": 1, "report_frequency": -1}]}
        status = sensecap_client.parse_station_status(payload)
        self.assertFalse(status["online"])
        self.assertIsNone(status["report_interval_minutes"])
        self.assertIsNone(status["battery_percent"])

    def test_error_code_or_empty_data_raises(self):
        """A non-"0" code or no device entry raises StationStatusError."""
        for payload in ({"code": "1001", "msg": "x"}, {"code": "0", "data": []}, [], None):
            with self.assertRaises(sensecap_client.StationStatusError):
                sensecap_client.parse_station_status(payload)

    def test_fetch_posts_device_euis_and_parses(self):
        """fetch_station_status() POSTs {"device_euis": [eui]} and parses a 200 response."""
        body = json.dumps({"code": "0", "data": [{"online_status": 1, "battery_status": 1}]}).encode()
        with mock.patch.object(http_client, "logged_request", return_value=(200, body)) as logged_request:
            status = sensecap_client.fetch_station_status(self.CONFIG, mock.MagicMock(), mock.MagicMock())
        request = logged_request.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertTrue(request.full_url.endswith("/view_device_running_status"))
        self.assertEqual(json.loads(request.data), {"device_euis": ["EUI"]})
        self.assertTrue(status["online"])

    def test_fetch_failures_raise(self):
        """A transport failure, non-200, or non-JSON body raises StationStatusError."""
        for kwargs in ({"side_effect": http_client.RequestFailed("down")},
                       {"return_value": (500, b"oops")}, {"return_value": (200, b"not json")}):
            with mock.patch.object(http_client, "logged_request", **kwargs):
                with self.assertRaises(sensecap_client.StationStatusError):
                    sensecap_client.fetch_station_status(self.CONFIG, mock.MagicMock(), mock.MagicMock())


if __name__ == "__main__":
    unittest.main()
