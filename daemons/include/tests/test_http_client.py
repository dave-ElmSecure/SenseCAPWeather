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
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)

    def _log_contents(self):
        with open(self.logger.active_path, encoding="utf-8") as f:
            return f.read()

    def test_successful_request_returns_status_and_body_and_logs_success(self):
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
        request = urllib.request.Request("http://example.test/404")
        exc = urllib.error.HTTPError("http://example.test/404", 404, "not found", {}, None)
        exc.read = lambda: b"not found body"

        with mock.patch("urllib.request.urlopen", side_effect=exc):
            status, body = http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertEqual((status, body), (404, b"not found body"))
        self.assertEqual(self.status_tracker.state["requests_failed"], 1)

    def test_url_error_raises_request_failed_and_logs_failure(self):
        request = urllib.request.Request("http://example.test/unreachable")
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaises(http_client.RequestFailed):
                http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertIn("FAILURE: test-op", self._log_contents())
        self.assertEqual(self.status_tracker.state["requests_failed"], 1)

    def test_timeout_raises_request_failed(self):
        request = urllib.request.Request("http://example.test/slow")
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(http_client.RequestFailed):
                http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

    def test_status_tracker_is_optional(self):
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
