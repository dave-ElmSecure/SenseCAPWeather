"""Tests for daemons/poller/src/sensecap_client.py.

Covers latest_reading_time_ms()'s newest-across-channels search and
no-usable-timestamp case, _parse_iso_to_epoch_ms()'s parsing,
_build_request()'s auth/query construction, and
fetch_latest_telemetry()'s failure paths (request failure, non-200
status, invalid JSON, no usable timestamp) plus its successful result.
"""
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


if __name__ == "__main__":
    unittest.main()
