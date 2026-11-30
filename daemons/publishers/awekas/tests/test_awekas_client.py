"""Tests for daemons/publishers/awekas/src/awekas_client.py.

Covers the MD5 password hash, the 25-field val string (positions, UTC
date/time, blanks for missing values), URL escaping, the masked logged
URL, and publish()'s OK / bad-login / other / HTTP-error / transport /
empty-values handling.
"""
import hashlib
import unittest
import urllib.parse
from unittest import mock

import testutil  # noqa: F401

import awekas_client as awekas
import http_client

#: A fake config, shared by the tests below.
CONFIG = {"host": "http://example.com/eingabe_pruefung.php", "username": "me", "password": "s3cret",
          "latitude": 48.2, "longitude": 16.4, "language": "en"}

#: 2024-01-01 13:05 UTC, epoch ms.
TS = 1704114300000

#: Every value convert_readings_to_awekas_values() can produce.
VALUES = {"temp": "21.4", "humidity": "56", "pressure": "1013.250", "dailyrain": "1.25", "wind": "9.0",
          "winddir": "180", "gust": "36.0", "uv": "4.57", "brightness": "12346", "soiltemp": "8.0",
          "rainrate": "0.50"}


class ValTests(unittest.TestCase):
    """Unit tests for password_hash() and build_val()."""

    def test_password_hash_is_md5_hex(self):
        """The password is sent as its unsalted MD5 hex digest."""
        self.assertEqual(awekas.password_hash("s3cret"), hashlib.md5(b"s3cret").hexdigest())

    def test_field_positions(self):
        """All 25 fields land in weewx's documented order, with UTC date/time."""
        fields = awekas.build_val(CONFIG, TS, VALUES, "HASH").split(";")
        self.assertEqual(len(fields), 25)
        self.assertEqual(fields[:10], ["me", "HASH", "01.01.2024", "13:05", "21.4", "56", "1013.250", "1.25",
                                       "9.0", "180"])
        self.assertEqual(fields[10:13], ["", "", ""])
        self.assertEqual(fields[13], "en")
        self.assertEqual(fields[15], "36.0")
        self.assertEqual(fields[16], "")
        self.assertEqual(fields[17:19], ["4.57", "12346"])
        self.assertEqual(fields[20:22], ["8.0", "0.50"])
        self.assertEqual(fields[22], awekas.SOFTWARE_NAME)
        self.assertEqual(fields[23:], ["16.4", "48.2"])

    def test_missing_values_are_blank(self):
        """A reading with only a temperature still has 25 fields, the rest blank."""
        fields = awekas.build_val(CONFIG, TS, {"temp": "5.0"}, "H").split(";")
        self.assertEqual(len(fields), 25)
        self.assertEqual(fields[4], "5.0")
        self.assertEqual(fields[5:10], ["", "", "", "", ""])

    def test_request_url_and_masked_log_url(self):
        """The request carries the real hash, keeps ;.: unescaped and escapes spaces; the logged URL masks the hash."""
        config = dict(CONFIG, username="my station")
        url = awekas.build_request(config, TS, VALUES).full_url
        self.assertIn(awekas.password_hash("s3cret"), url)
        self.assertIn("val=my%20station;", url)
        self.assertIn(";01.01.2024;13:05;", url)
        logged = awekas.logged_url(config, TS, VALUES)
        self.assertNotIn(awekas.password_hash("s3cret"), logged)
        self.assertEqual(urllib.parse.unquote(logged.split("val=")[1]).split(";")[1], "********")


class PublishTests(unittest.TestCase):
    """Unit tests for awekas_client.publish()."""

    def _publish(self, **kwargs):
        """Run publish() with logged_request mocked by `kwargs`; returns (result, mock)."""
        with mock.patch.object(http_client, "logged_request", **kwargs) as logged_request:
            return awekas.publish(CONFIG, mock.MagicMock(), mock.MagicMock(), TS, VALUES), logged_request

    def test_ok_succeeds_and_passes_masked_url(self):
        """A first line starting OK is success, and the masked URL is what's logged."""
        result, logged_request = self._publish(return_value=(200, b"\nOK\n"))
        self.assertEqual(result, "OK")
        self.assertNotIn(awekas.password_hash("s3cret"), logged_request.call_args.kwargs["logged_url"])

    def test_failures_raise(self):
        """Bad login, any other answer, an empty body, an HTTP error and a transport failure all raise."""
        for kwargs in ({"return_value": (200, b"Benutzer/Passwort Fehler")}, {"return_value": (200, b"Fehler")},
                       {"return_value": (200, b"\n\n")}, {"return_value": (500, b"x")},
                       {"side_effect": http_client.RequestFailed("down")}):
            with self.assertRaises(awekas.AwekasPublishError, msg=str(kwargs)):
                self._publish(**kwargs)

    def test_empty_values_raise_without_sending(self):
        """No values: raise without sending."""
        with mock.patch.object(http_client, "logged_request") as logged_request:
            with self.assertRaises(awekas.AwekasPublishError):
                awekas.publish(CONFIG, mock.MagicMock(), mock.MagicMock(), TS, {})
        logged_request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
