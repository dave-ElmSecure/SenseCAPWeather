"""Tests for daemons/publishers/openweathermap/src/owm_client.py.

Covers the registration and measurement requests' URLs and JSON bodies,
register_station()'s ID parsing (both "ID" and "id") and failures, and
publish()'s 204/error/transport/empty-fields handling.
"""
import json
import unittest
from unittest import mock

import testutil  # noqa: F401

import http_client
import owm_client

#: A fake config, shared by the tests below.
CONFIG = {"host": "https://example.com/data/3.0", "api_key": "s3cret", "external_id": "ext1",
          "station_name": "Home", "latitude": 47.6, "longitude": -122.3, "altitude": 50.0}


class RequestTests(unittest.TestCase):
    """Unit tests for the two request builders."""

    def test_registration_request(self):
        """POST /stations?appid=… with the station's identity and position as JSON."""
        request = owm_client.build_registration_request(CONFIG)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "https://example.com/data/3.0/stations?appid=s3cret")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(request.data), {"external_id": "ext1", "name": "Home", "latitude": 47.6,
                                                    "longitude": -122.3, "altitude": 50.0})

    def test_measurement_request(self):
        """POST /measurements?appid=… with a one-element array carrying station_id and dt in seconds."""
        request = owm_client.build_measurement_request(CONFIG, "st1", 1704067200999, {"temperature": 20.0})
        self.assertTrue(request.full_url.endswith("/measurements?appid=s3cret"))
        self.assertEqual(json.loads(request.data), [{"station_id": "st1", "dt": 1704067200, "temperature": 20.0}])

    def test_logged_url_masks_appid(self):
        """The shared redaction masks the API key in what gets logged."""
        self.assertNotIn("s3cret", http_client.redact_url(owm_client.build_registration_request(CONFIG).full_url))


class RegisterStationTests(unittest.TestCase):
    """Unit tests for owm_client.register_station()."""

    def _register(self, **kwargs):
        """Run register_station() with logged_request mocked by `kwargs`."""
        with mock.patch.object(http_client, "logged_request", **kwargs):
            return owm_client.register_station(CONFIG, mock.MagicMock(), mock.MagicMock())

    def test_reads_uppercase_or_lowercase_id(self):
        """A 201 answer's "ID" (as the docs' example) or "id" is the station ID."""
        self.assertEqual(self._register(return_value=(201, b'{"ID": "583436dd"}')), "583436dd")
        self.assertEqual(self._register(return_value=(201, b'{"id": "abc"}')), "abc")

    def test_failures_raise(self):
        """An error status, a non-JSON body, a body with no ID, and a transport failure all raise."""
        for kwargs in ({"return_value": (401, b'{"message": "Invalid API key"}')},
                       {"return_value": (201, b"nope")}, {"return_value": (201, b"{}")},
                       {"side_effect": http_client.RequestFailed("down")}):
            with self.assertRaises(owm_client.OwmPublishError):
                self._register(**kwargs)


class PublishTests(unittest.TestCase):
    """Unit tests for owm_client.publish()."""

    def _publish(self, fields=None, **kwargs):
        """Run publish() with logged_request mocked by `kwargs`."""
        with mock.patch.object(http_client, "logged_request", **kwargs):
            return owm_client.publish(CONFIG, mock.MagicMock(), mock.MagicMock(), "st1", 1704067200000,
                                      {"temperature": 20.0} if fields is None else fields)

    def test_204_succeeds(self):
        """HTTP 204 is success."""
        self.assertEqual(self._publish(return_value=(204, b"")), "HTTP 204")

    def test_errors_raise_with_message(self):
        """An error status raises, carrying OWM's message."""
        with self.assertRaises(owm_client.OwmPublishError) as ctx:
            self._publish(return_value=(400, b'{"code": 400001, "message": "bad dt"}'))
        self.assertIn("bad dt", str(ctx.exception))
        with self.assertRaises(owm_client.OwmPublishError):
            self._publish(side_effect=http_client.RequestFailed("down"))

    def test_empty_fields_raise_without_sending(self):
        """No fields: raise without sending."""
        with mock.patch.object(http_client, "logged_request") as logged_request:
            with self.assertRaises(owm_client.OwmPublishError):
                owm_client.publish(CONFIG, mock.MagicMock(), mock.MagicMock(), "st1", 1, {})
        logged_request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
