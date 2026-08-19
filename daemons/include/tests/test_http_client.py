"""Tests for daemons/include/src/http_client.py.

Covers logged_request()'s success/non-2xx/HTTPError/URLError/timeout
outcomes, confirming each is logged with the correct SUCCESS/FAILURE
prefix, recorded on the status tracker, and returned or raised as
documented — plus that the status_tracker argument is genuinely optional.
"""
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client


class HttpClientTests(unittest.TestCase):
    """Unit tests for http_client.logged_request()."""

    def setUp(self):
        """Create a real DailyRotatingLogger and StatusTracker backed by a temp directory, so log/status output can be inspected directly."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)

    def _log_contents(self):
        """Return the full text currently written to the active log file."""
        with open(self.logger.active_path, encoding="utf-8") as f:
            return f.read()

    def test_successful_request_returns_status_and_body_and_logs_success(self):
        """A 2xx response must be returned as (status, body), logged with a SUCCESS prefix, and counted as a success."""
        request = urllib.request.Request("http://example.test/ok")
        response = mock.MagicMock()
        response.status = 200
        response.read.return_value = b"body"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            status, body = http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertEqual((status, body), (200, b"body"))
        self.assertIn("SUCCESS: test-op", self._log_contents())
        self.assertEqual(self.status_tracker.state["requests_succeeded"], 1)

    def test_non_2xx_response_is_returned_not_raised_and_logged_as_failure(self):
        """A completed non-2xx response must be returned (not raised), logged with a FAILURE prefix, and counted as a failure."""
        request = urllib.request.Request("http://example.test/bad")
        response = mock.MagicMock()
        response.status = 500
        response.read.return_value = b"error body"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            status, body = http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertEqual((status, body), (500, b"error body"))
        self.assertIn("FAILURE: test-op", self._log_contents())
        self.assertEqual(self.status_tracker.state["requests_failed"], 1)

    def test_http_error_is_treated_as_a_completed_response(self):
        """An HTTPError (server responded with a non-2xx status) must be treated as a completed response, not raised as RequestFailed."""
        request = urllib.request.Request("http://example.test/404")
        exc = urllib.error.HTTPError("http://example.test/404", 404, "not found", {}, None)
        exc.read = lambda: b"not found body"

        with mock.patch("urllib.request.urlopen", side_effect=exc):
            status, body = http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertEqual((status, body), (404, b"not found body"))
        self.assertEqual(self.status_tracker.state["requests_failed"], 1)

    def test_url_error_raises_request_failed_and_logs_failure(self):
        """A URLError (host unreachable) must raise RequestFailed, having already logged a FAILURE line and recorded the failure."""
        request = urllib.request.Request("http://example.test/unreachable")
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaises(http_client.RequestFailed):
                http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertIn("FAILURE: test-op", self._log_contents())
        self.assertEqual(self.status_tracker.state["requests_failed"], 1)

    def test_timeout_raises_request_failed(self):
        """A socket timeout must raise RequestFailed."""
        request = urllib.request.Request("http://example.test/slow")
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(http_client.RequestFailed):
                http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

    def test_status_tracker_is_optional(self):
        """Passing status_tracker=None must still work — the request completes normally with no tracker update."""
        request = urllib.request.Request("http://example.test/ok")
        response = mock.MagicMock()
        response.status = 200
        response.read.return_value = b"body"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            status, body = http_client.logged_request(request, "test-op", self.logger, status_tracker=None)
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
