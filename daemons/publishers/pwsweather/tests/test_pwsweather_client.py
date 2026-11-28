"""Tests for daemons/publishers/pwsweather/src/pwsweather_client.py.

Covers _format_dateutc()'s formatting, build_request()'s URL/credential
construction, and publish()'s empty-fields guard, success path, and
error paths (non-200 status, a 200 whose body reports a rejection,
and a transport-level failure).
"""
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client
import pwsweather_client as pws


class FormatDateutcTests(unittest.TestCase):
    """Unit tests for pwsweather_client._format_dateutc()."""

    def test_formats_utc_string(self):
        """An epoch-millisecond timestamp must format as PWS's expected "YYYY-MM-DD HH:MM:SS" UTC string."""
        self.assertEqual(pws._format_dateutc(1704067200000), "2024-01-01 00:00:00")


class BuildRequestTests(unittest.TestCase):
    """Unit tests for pwsweather_client.build_request()."""

    def test_includes_credentials_and_fields(self):
        """The built request must be a GET whose URL includes the station ID/password, the updateraw action, and every supplied field."""
        config = {"host": "https://example.com/upload", "station_id": "K1", "station_key": "secret"}
        request = pws.build_request(config, 1704067200000, {"tempf": 68.0})
        url = request.full_url
        self.assertIn("ID=K1", url)
        self.assertIn("PASSWORD=secret", url)
        self.assertIn("action=updateraw", url)
        self.assertIn("tempf=68.0", url)
        self.assertEqual(request.get_method(), "GET")


class PublishTests(unittest.TestCase):
    """Unit tests for pwsweather_client.publish()."""

    def setUp(self):
        """Create a real DailyRotatingLogger, StatusTracker, and fake PWSWeather config for use by each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)
        self.config = {"host": "https://example.com/upload", "station_id": "K1", "station_key": "secret"}

    def test_empty_fields_raises_without_sending(self):
        """An empty fields dict must raise PWSPublishError without ever attempting the HTTP request."""
        with mock.patch.object(http_client, "logged_request") as logged_request:
            with self.assertRaises(pws.PWSPublishError):
                pws.publish(self.config, self.logger, self.status_tracker, 1704067200000, {})
        logged_request.assert_not_called()

    def test_successful_publish_returns_confirmation_text(self):
        """A plain 200 response must return its body text."""
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"success")):
            result = pws.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})
        self.assertEqual(result, "success")

    def test_non_200_status_raises(self):
        """A non-200 HTTP status must raise PWSPublishError."""
        with mock.patch.object(http_client, "logged_request", return_value=(500, b"error")):
            with self.assertRaises(pws.PWSPublishError):
                pws.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})

    def test_200_with_error_line_raises(self):
        """A 200 response with a line starting "ERROR" (bad station ID/API key) must raise PWSPublishError."""
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"ERROR: Not a valid Station ID")):
            with self.assertRaises(pws.PWSPublishError):
                pws.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})

    def test_200_with_invalid_line_raises(self):
        """A 200 response with a line containing "invalid" must raise PWSPublishError."""
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"ok\ndata invalid: tempf")):
            with self.assertRaises(pws.PWSPublishError):
                pws.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})

    def test_200_with_other_body_is_accepted(self):
        """PWSWeather sends no fixed confirmation, so a 200 body with neither marker (even an empty one) counts as accepted."""
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"Data Logged and posted")):
            result = pws.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})
        self.assertEqual(result, "Data Logged and posted")
        with mock.patch.object(http_client, "logged_request", return_value=(200, b"")):
            self.assertEqual(pws.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0}), "")

    def test_transport_failure_raises(self):
        """A transport-level failure (RequestFailed) must be converted to PWSPublishError."""
        with mock.patch.object(http_client, "logged_request", side_effect=http_client.RequestFailed("down")):
            with self.assertRaises(pws.PWSPublishError):
                pws.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"tempf": 68.0})


if __name__ == "__main__":
    unittest.main()
