"""Tests for daemons/publishers/weather_underground/src/wunderground_client.py.

Covers _format_dateutc()'s formatting, build_request()'s URL/credential
construction, and publish()'s empty-fields guard, success path, and
error paths (non-200 status, a 200 without the expected "success" body,
and a transport-level failure).
"""
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client
import wunderground_client as wu


class FormatDateutcTests(unittest.TestCase):
    """Unit tests for wunderground_client._format_dateutc()."""

    def test_formats_utc_string(self):
        """An epoch-millisecond timestamp must format as PWS's expected "YYYY-MM-DD HH:MM:SS" UTC string."""
        self.assertEqual(wu._format_dateutc(1704067200000), "2024-01-01 00:00:00")


class BuildRequestTests(unittest.TestCase):
    """Unit tests for wunderground_client.build_request()."""

    def test_includes_credentials_and_fields(self):
        """The built request must be a GET whose URL includes the station ID/password, the updateraw action, and every supplied field."""
        config = {"host": "https://example.com/upload", "station_id": "K1", "station_key": "secret"}
        request = wu.build_request(config, 1704067200000, {"tempf": 68.0})
        url = request.full_url
        self.assertIn("ID=K1", url)
        self.assertIn("PASSWORD=secret", url)
        self.assertIn("action=updateraw", url)
        self.assertIn("tempf=68.0", url)
        self.assertEqual(request.get_method(), "GET")


class PublishTests(unittest.TestCase):
    """Unit tests for wunderground_client.publish()."""

    def setUp(self):
        """Create a real DailyRotatingLogger, StatusTracker, and fake Weather Underground config for use by each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)
        self.config = {"host": "https://example.com/upload", "station_id": "K1", "station_key": "secret"}

    def test_empty_fields_raises_without_sending(self):
        """An empty fields dict must raise WUPublishError without ever attempting the HTTP request."""
        with mock.patch.object(http_client, "logged_request") as logged_request:
            with self.assertRaises(wu.WUPublishError):
                wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {})
        logged_request.assert_not_called()

    def test_successful_publish_returns_confirmation_text(self):
        """A 200 response with a "success" body must return that confirmation text."""
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"success")):
            result = wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})
        self.assertEqual(result, "success")

    def test_non_200_status_raises(self):
        """A non-200 HTTP status must raise WUPublishError."""
        with mock.patch.object(http_client, "logged_request", return_value=(500, b"error")):
            with self.assertRaises(wu.WUPublishError):
                wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})

    def test_200_without_success_confirmation_raises(self):
        """A 200 response whose body isn't the expected "success" confirmation must raise WUPublishError."""
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"INVALID PASSWORD")):
            with self.assertRaises(wu.WUPublishError):
                wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})

    def test_transport_failure_raises(self):
        """A transport-level failure (RequestFailed) must be converted to WUPublishError."""
        with mock.patch.object(http_client, "logged_request", side_effect=http_client.RequestFailed("down")):
            with self.assertRaises(wu.WUPublishError):
                wu.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})


if __name__ == "__main__":
    unittest.main()
