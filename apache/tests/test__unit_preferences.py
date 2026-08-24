"""Tests for apache/cgi-bin/_unit_preferences.py: current_units()'s cookie
reading/validation/fallback-to-default behavior for each of the three unit
categories.
"""
import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _unit_preferences as up


class CurrentUnitsTests(unittest.TestCase):
    """Unit tests for _unit_preferences.current_units()."""

    def test_no_cookies_uses_defaults(self):
        """With no HTTP_COOKIE header at all, every category must fall back to its default."""
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                up.current_units(),
                {"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"},
            )

    def test_valid_cookies_are_respected(self):
        """A valid cookie value for each category must be used as-is."""
        cookie = "unit_temperature=celsius; unit_pressure=hPa; unit_speed=kph"
        with mock.patch.dict(os.environ, {"HTTP_COOKIE": cookie}):
            self.assertEqual(
                up.current_units(),
                {"temperature": "celsius", "pressure": "hPa", "speed": "kph"},
            )

    def test_unrecognized_cookie_value_falls_back_to_default(self):
        """A cookie naming a value outside that category's option set must fall back to the default, not propagate the garbage value."""
        with mock.patch.dict(os.environ, {"HTTP_COOKIE": "unit_temperature=kelvin"}):
            self.assertEqual(up.current_units()["temperature"], "fahrenheit")

    def test_missing_single_cookie_falls_back_to_default_for_that_category_only(self):
        """One category's cookie being absent must not affect the others."""
        with mock.patch.dict(os.environ, {"HTTP_COOKIE": "unit_pressure=mmHg"}):
            units = up.current_units()
        self.assertEqual(units, {"temperature": "fahrenheit", "pressure": "mmHg", "speed": "knots"})

    def test_smoots_per_fortnight_cookie_is_respected(self):
        """The whimsical "smootsPerFortnight" speed option must be accepted like any other valid choice."""
        with mock.patch.dict(os.environ, {"HTTP_COOKIE": "unit_speed=smootsPerFortnight"}):
            self.assertEqual(up.current_units()["speed"], "smootsPerFortnight")

    def test_malformed_cookie_header_falls_back_to_defaults_rather_than_raising(self):
        """A garbled HTTP_COOKIE value (no `name=value` pairs at all) must not raise — every category still falls back to its default."""
        with mock.patch.dict(os.environ, {"HTTP_COOKIE": "not a cookie;;;==="}):
            self.assertEqual(
                up.current_units(),
                {"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"},
            )


if __name__ == "__main__":
    unittest.main()
