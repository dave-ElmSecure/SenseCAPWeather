"""Tests for daemons/publishers/windy/src/windy_client.py.

Covers build_request()'s URL, timestamp, and Bearer-header construction,
parse_retry_after()'s parsing and fallbacks, and publish()'s handling of
each documented Windy response (200, 400, 401, 409, 429), an unexpected
status, a transport failure, and the empty-fields guard.
"""
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client
import windy_client as windy

#: A fake config, shared by the tests below.
CONFIG = {"host": "https://example.com/update", "station_id": "abc123", "station_password": "s3cret"}


class BuildRequestTests(unittest.TestCase):
    """Unit tests for windy_client.build_request()."""

    def test_query_and_header(self):
        """The request is a GET with id/ts/fields in the query and the password only in a Bearer header."""
        request = windy.build_request(CONFIG, 1704067200999, {"temp": 20.0})
        url = request.full_url
        self.assertEqual(request.get_method(), "GET")
        self.assertIn("id=abc123", url)
        self.assertIn("ts=1704067200", url)  # whole seconds, truncated
        self.assertIn("temp=20.0", url)
        self.assertIn("softwaretype=SenseCAP-Windy-Publisher", url)
        self.assertNotIn("s3cret", url)
        self.assertEqual(request.get_header("Authorization"), "Bearer s3cret")


class ParseRetryAfterTests(unittest.TestCase):
    """Unit tests for windy_client.parse_retry_after()."""

    def test_parses_iso_z_timestamp(self):
        """Windy's documented example parses to the matching epoch seconds."""
        self.assertEqual(windy.parse_retry_after(b'{"retry_after": "2024-03-30T12:40:00.000Z"}'), 1711802400.0)

    def test_naive_timestamp_is_utc(self):
        """A timestamp with no zone is taken as UTC."""
        self.assertEqual(windy.parse_retry_after(b'{"retry_after": "2024-03-30T12:40:00"}'), 1711802400.0)

    def test_unparseable_bodies_give_none(self):
        """Non-JSON, missing, and malformed retry_after values all give None."""
        for body in (b"", b"slow down", b"{}", b'{"retry_after": "soon"}', b"[1]"):
            self.assertIsNone(windy.parse_retry_after(body), body)


class PublishTests(unittest.TestCase):
    """Unit tests for windy_client.publish()."""

    def setUp(self):
        """Create a real logger and status tracker in a temporary directory."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)

    def _publish(self, response=None, side_effect=None):
        """Runs publish() with http_client.logged_request mocked to `response` / `side_effect`."""
        with mock.patch.object(http_client, "logged_request", return_value=response, side_effect=side_effect):
            return windy.publish(CONFIG, self.logger, self.status_tracker, 1704067200000, {"temp": 20.0})

    def test_empty_fields_raises_without_sending(self):
        """An empty fields dict raises without attempting the request."""
        with mock.patch.object(http_client, "logged_request") as logged_request:
            with self.assertRaises(windy.WindyPublishError):
                windy.publish(CONFIG, self.logger, self.status_tracker, 1704067200000, {})
        logged_request.assert_not_called()

    def test_200_returns_body(self):
        """HTTP 200 is accepted and returns the body text."""
        self.assertEqual(self._publish((200, b"OK")), "OK")

    def test_409_duplicate_counts_as_published(self):
        """HTTP 409 (duplicate) means Windy already has this payload, so it counts as published."""
        self.assertEqual(self._publish((409, b"dup")), "duplicate (already received)")

    def test_429_raises_rate_limited_with_retry_after(self):
        """HTTP 429 raises WindyRateLimited carrying the parsed retry_after."""
        with self.assertRaises(windy.WindyRateLimited) as ctx:
            self._publish((429, b'{"retry_after": "2024-03-30T12:40:00.000Z"}'))
        self.assertEqual(ctx.exception.retry_after, 1711802400.0)

    def test_400_401_and_unexpected_status_raise(self):
        """HTTP 400, 401, and any other status raise WindyPublishError (not the rate-limit subclass)."""
        for status in (400, 401, 500):
            with self.assertRaises(windy.WindyPublishError) as ctx:
                self._publish((status, b"nope"))
            self.assertNotIsInstance(ctx.exception, windy.WindyRateLimited)

    def test_transport_failure_raises(self):
        """A transport-level RequestFailed becomes WindyPublishError."""
        with self.assertRaises(windy.WindyPublishError):
            self._publish(side_effect=http_client.RequestFailed("down"))


if __name__ == "__main__":
    unittest.main()
