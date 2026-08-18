import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client
import wunderground_client as wu


class FormatDateutcTests(unittest.TestCase):
    def test_formats_utc_string(self):
        self.assertEqual(wu._format_dateutc(1704067200000), "2024-01-01 00:00:00")


class BuildRequestTests(unittest.TestCase):
    def test_includes_credentials_and_fields(self):
        config = {"host": "https://example.com/upload", "station_id": "K1", "station_key": "secret"}
        request = wu.build_request(config, 1704067200000, {"tempf": 68.0})
        url = request.full_url
        self.assertIn("ID=K1", url)
        self.assertIn("PASSWORD=secret", url)
        self.assertIn("action=updateraw", url)
        self.assertIn("tempf=68.0", url)
        self.assertEqual(request.get_method(), "GET")


class PublishTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)
        self.config = {"host": "https://example.com/upload", "station_id": "K1", "station_key": "secret"}

    def test_empty_fields_raises_without_sending(self):
        with mock.patch.object(http_client, "logged_request") as logged_request:
            with self.assertRaises(wu.WUPublishError):
                wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {})
        logged_request.assert_not_called()

    def test_successful_publish_returns_confirmation_text(self):
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"success")):
            result = wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})
        self.assertEqual(result, "success")

    def test_non_200_status_raises(self):
        with mock.patch.object(http_client, "logged_request", return_value=(500, b"error")):
            with self.assertRaises(wu.WUPublishError):
                wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})

    def test_200_without_success_confirmation_raises(self):
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"INVALID PASSWORD")):
            with self.assertRaises(wu.WUPublishError):
                wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})

    def test_transport_failure_raises(self):
        with mock.patch.object(http_client, "logged_request", side_effect=http_client.RequestFailed("down")):
            with self.assertRaises(wu.WUPublishError):
                wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})


if __name__ == "__main__":
    unittest.main()
