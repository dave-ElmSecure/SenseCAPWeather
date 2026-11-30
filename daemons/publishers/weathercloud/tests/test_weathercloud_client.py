"""Tests for daemons/publishers/weathercloud/src/weathercloud_client.py.

Covers build_request()'s URL, and publish()'s handling of a "200" body,
each documented error body, an HTTP error status, a transport failure,
and the empty-fields guard.
"""
import unittest
from unittest import mock

import testutil  # noqa: F401

import http_client
import weathercloud_client as wc

#: A fake config, shared by the tests below.
CONFIG = {"host": "http://example.com/v01/set", "weathercloud_id": "abc123", "weathercloud_key": "s3cret"}


class BuildRequestTests(unittest.TestCase):
    """Unit tests for weathercloud_client.build_request()."""

    def test_query(self):
        """The GET carries wid, key, ver, type and the fields in the query string."""
        url = wc.build_request(CONFIG, {"temp": 214}).full_url
        self.assertTrue(url.startswith("http://example.com/v01/set?"))
        for part in ("wid=abc123", "key=s3cret", "temp=214", "type=481", "ver=SenseCAP-Weathercloud-Publisher"):
            self.assertIn(part, url)

    def test_logged_url_masks_key(self):
        """The shared redaction masks the key in what gets logged."""
        logged = http_client.redact_url(wc.build_request(CONFIG, {"temp": 214}).full_url)
        self.assertNotIn("s3cret", logged)
        self.assertIn("wid=abc123", logged)


class PublishTests(unittest.TestCase):
    """Unit tests for weathercloud_client.publish()."""

    def _publish(self, **kwargs):
        """Runs publish() with http_client.logged_request mocked by `kwargs`."""
        with mock.patch.object(http_client, "logged_request", **kwargs):
            return wc.publish(CONFIG, mock.MagicMock(), mock.MagicMock(), {"temp": 214})

    def test_200_body_succeeds(self):
        """A body of "200" is success."""
        self.assertEqual(self._publish(return_value=(200, b"200\n")), "200")

    def test_429_body_raises_rate_limited(self):
        """A body of "429" raises WeathercloudRateLimited."""
        with self.assertRaises(wc.WeathercloudRateLimited):
            self._publish(return_value=(200, b"429"))

    def test_error_bodies_and_statuses_raise(self):
        """Other error bodies, unknown bodies, and HTTP error statuses raise WeathercloudPublishError."""
        for response in ((200, b"401"), (200, b"400"), (200, b"what"), (500, b"oops")):
            with self.assertRaises(wc.WeathercloudPublishError) as ctx:
                self._publish(return_value=response)
            self.assertNotIsInstance(ctx.exception, wc.WeathercloudRateLimited)

    def test_transport_failure_raises(self):
        """A RequestFailed becomes WeathercloudPublishError."""
        with self.assertRaises(wc.WeathercloudPublishError):
            self._publish(side_effect=http_client.RequestFailed("down"))

    def test_empty_fields_raise_without_sending(self):
        """No fields: raise without sending."""
        with mock.patch.object(http_client, "logged_request") as logged_request:
            with self.assertRaises(wc.WeathercloudPublishError):
                wc.publish(CONFIG, mock.MagicMock(), mock.MagicMock(), {})
        logged_request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
