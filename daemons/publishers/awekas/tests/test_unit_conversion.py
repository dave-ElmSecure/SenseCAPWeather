"""Tests for daemons/publishers/awekas/src/unit_conversion.py.

Covers each value's unit and formatting, the daily rain total via a
DailyRainTracker, and tolerance of unparseable values.
"""
import os
import tempfile
import unittest

import testutil  # noqa: F401

import daily_rain_tracker
import unit_conversion as uc


def reading(**values):
    """A one-channel SenseCAP data array from m<measurement_id>=value keyword args."""
    return [{"points": [{"measurement_id": k[1:], "measurement_value": v} for k, v in values.items()]}]


class ConvertTests(unittest.TestCase):
    """Unit tests for convert_readings_to_awekas_values()."""

    def test_values_are_converted_and_formatted(self):
        """Each measurement becomes its AWEKAS value as a formatted string, in AWEKAS's unit."""
        values = uc.convert_readings_to_awekas_values(reading(
            m4097=21.43, m4098=55.6, m4101=101325, m4104=361, m4105=2.5, m4113=-0.1,
            m4190=4.567, m4191=10, m4099=12345.6, m4102=-0.04,
        ))
        self.assertEqual(values, {
            "temp": "21.4", "humidity": "56", "pressure": "1013.250", "winddir": "1", "wind": "9.0",
            "rainrate": "0.00", "uv": "4.57", "gust": "36.0", "brightness": "12346", "soiltemp": "0",
        })

    def test_unparseable_values_are_left_out(self):
        """Non-numeric, NaN and unknown measurements produce no value."""
        self.assertEqual(uc.convert_readings_to_awekas_values(reading(m4097="x", m4098=float("nan"), m1=2)), {})

    def test_daily_rain(self):
        """With a tracker, 4213 becomes rain since local midnight in mm."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tracker = daily_rain_tracker.DailyRainTracker(os.path.join(tmpdir, "rain.json"))
            uc.convert_readings_to_awekas_values(reading(m4213=10), 1_800_000_000_000, tracker)
            values = uc.convert_readings_to_awekas_values(reading(m4213=11.25), 1_800_000_060_000, tracker)
        self.assertEqual(values["dailyrain"], "1.25")


if __name__ == "__main__":
    unittest.main()
