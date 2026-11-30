"""Tests for daemons/notifier/src/ntfy_client.py.

Covers build_request()'s URL, body and headers (with and without an
access token), the masked logged URL, and send()'s handling of a 200,
an error status and a transport failure.
"""
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client
import ntfy_client

#: A fake config, shared by the tests below.
CFG = {"server": "https://ntfy.example.com", "topic": "s3cret-topic", "token": None, "priority": "high"}


class BuildRequestTests(unittest.TestCase):
    """Unit tests for ntfy_client.build_request()."""

    def test_post_to_topic_with_headers(self):
        """The request POSTs the UTF-8 message to <server>/<topic> with Title/Priority/Tags headers."""
        request = ntfy_client.build_request(CFG, "Weather station offline", "Battery 9% — low", "warning")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "https://ntfy.example.com/s3cret-topic")
        self.assertEqual(request.data, "Battery 9% — low".encode("utf-8"))
        self.assertEqual(request.get_header("Title"), "Weather station offline")
        self.assertEqual(request.get_header("Priority"), "high")
        self.assertEqual(request.get_header("Tags"), "warning")
        self.assertIsNone(request.get_header("Authorization"))

    def test_token_goes_in_bearer_header(self):
        """A configured access token is sent as a Bearer Authorization header."""
        request = ntfy_client.build_request(dict(CFG, token="tk_abc"), "t", "m", "warning")
        self.assertEqual(request.get_header("Authorization"), "Bearer tk_abc")

    def test_non_latin1_title_is_made_header_safe(self):
        """A title character outside Latin-1 is replaced rather than crashing the send."""
        request = ntfy_client.build_request(CFG, "Rain ☔", "m", "warning")
        self.assertEqual(request.get_header("Title"), "Rain ?")

    def test_logged_url_masks_the_topic(self):
        """The URL written to the log never contains the topic."""
        self.assertEqual(ntfy_client.logged_url(CFG), "https://ntfy.example.com/********")


class SendTests(unittest.TestCase):
    """Unit tests for ntfy_client.send()."""

    def setUp(self):
        """Create a real logger and status tracker in a temporary directory."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)

    def _send(self, **kwargs):
        """Run send() with http_client.logged_request mocked by `kwargs`; returns the mock."""
        with mock.patch.object(http_client, "logged_request", **kwargs) as logged_request:
            ntfy_client.send(CFG, self.logger, self.status_tracker, "t", "m", "warning")
        return logged_request

    def test_200_succeeds_and_logs_masked_url(self):
        """HTTP 200 returns normally, and the masked URL is what's handed over for logging."""
        logged_request = self._send(return_value=(200, b"{}"))
        self.assertEqual(logged_request.call_args.kwargs["logged_url"], "https://ntfy.example.com/********")

    def test_error_status_raises(self):
        """Any non-200 status (e.g. 403 bad token, 429 rate limit) raises NtfyError."""
        for status in (401, 403, 429, 500):
            with self.assertRaises(ntfy_client.NtfyError):
                self._send(return_value=(status, b'{"error":"x"}'))

    def test_transport_failure_raises(self):
        """A RequestFailed becomes NtfyError."""
        with self.assertRaises(ntfy_client.NtfyError):
            self._send(side_effect=http_client.RequestFailed("down"))


if __name__ == "__main__":
    unittest.main()
