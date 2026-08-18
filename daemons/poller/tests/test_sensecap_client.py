import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client
import sensecap_client


class LatestReadingTimeMsTests(unittest.TestCase):
    def test_finds_newest_across_channels(self):
        payload = {
            "data": [
                {"points": [{"time": "2024-01-01T00:00:00.000Z"}]},
                {"points": [{"time": "2024-06-01T00:00:00.000Z"}, {"time": "2024-03-01T00:00:00.000Z"}]},
            ]
        }
        expected = sensecap_client._parse_iso_to_epoch_ms("2024-06-01T00:00:00.000Z")
        self.assertEqual(sensecap_client.latest_reading_time_ms(payload), expected)

    def test_no_usable_timestamps_returns_none(self):
        self.assertIsNone(sensecap_client.latest_reading_time_ms({}))
        self.assertIsNone(sensecap_client.latest_reading_time_ms({"data": [{"points": [{"time": "garbage"}]}]}))


class ParseIsoToEpochMsTests(unittest.TestCase):
    def test_parses_z_suffix(self):
        self.assertIsInstance(sensecap_client._parse_iso_to_epoch_ms("2024-01-01T00:00:00.000Z"), int)

    def test_none_returns_none(self):
        self.assertIsNone(sensecap_client._parse_iso_to_epoch_ms(None))


class BuildRequestTests(unittest.TestCase):
    def test_includes_basic_auth_and_device_eui(self):
        config = {"host": "https://example.com/api", "api_id": "id", "api_key": "key"}
        request = sensecap_client._build_request("EUI123", config)
        self.assertIn("device_eui=EUI123", request.full_url)
        self.assertTrue(request.get_header("Authorization").startswith("Basic "))


class FetchLatestTelemetryTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)
        self.config = {"host": "https://example.com/api", "api_id": "id", "api_key": "key", "device_eui": "EUI"}

    def test_request_failure_raises_telemetry_error(self):
        with mock.patch.object(http_client, "logged_request", side_effect=http_client.RequestFailed("down")):
            with self.assertRaises(sensecap_client.TelemetryError):
                sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)

    def test_non_200_status_raises_telemetry_error(self):
        with mock.patch.object(http_client, "logged_request", return_value=(500, b"error")):
            with self.assertRaises(sensecap_client.TelemetryError):
                sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)

    def test_invalid_json_raises_telemetry_error(self):
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"not json")):
            with self.assertRaises(sensecap_client.TelemetryError):
                sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)

    def test_no_usable_timestamp_raises_telemetry_error(self):
        with mock.patch.object(http_client, "logged_request", return_value=(200, b'{"data": []}')):
            with self.assertRaises(sensecap_client.TelemetryError):
                sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)

    def test_successful_fetch_returns_payload_and_timestamp(self):
        body = b'{"data": [{"points": [{"time": "2024-01-01T00:00:00.000Z"}]}]}'
        with mock.patch.object(http_client, "logged_request", return_value=(200, body)):
            payload, timestamp_ms = sensecap_client.fetch_latest_telemetry(self.config, self.logger, self.status_tracker)
        self.assertEqual(timestamp_ms, sensecap_client._parse_iso_to_epoch_ms("2024-01-01T00:00:00.000Z"))
        self.assertEqual(payload["data"][0]["points"][0]["time"], "2024-01-01T00:00:00.000Z")


if __name__ == "__main__":
    unittest.main()
