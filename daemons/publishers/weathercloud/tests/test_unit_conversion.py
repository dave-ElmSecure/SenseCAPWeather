"""Tests for daemons/publishers/weathercloud/src/unit_conversion.py.

Covers the ×10 field conversions, the computed dew point / wind chill /
heat index, the daily rain total via a DailyRainTracker, and tolerance
of missing or unparseable values.
"""
import os
import tempfile
import unittest

import testutil  # noqa: F401

import daily_rain_tracker
import unit_conversion as uc


def reading(**values):
    """A one-channel SenseCAP data array from measurement_id=value keyword args (ids prefixed 'm')."""
    return [{"points": [{"measurement_id": k[1:], "measurement_value": v} for k, v in values.items()]}]


class FieldTests(unittest.TestCase):
    """Unit tests for convert_readings_to_weathercloud_fields()."""

    def test_direct_fields_are_scaled(self):
        """Each direct measurement lands in its field(s) in Weathercloud's ×10 form."""
        fields = uc.convert_readings_to_weathercloud_fields(reading(
            m4097=21.43, m4098=55.6, m4101=101325, m4104=361, m4105=3.27, m4113=-0.2, m4190=4.5, m4191=7.81,
        ))
        self.assertEqual(fields["temp"], 214)
        self.assertEqual(fields["hum"], 56)
        self.assertEqual(fields["bar"], 10132)
        self.assertEqual(fields["wdir"], 1)
        self.assertEqual(fields["wdiravg"], 1)
        self.assertEqual(fields["wspd"], 33)
        self.assertEqual(fields["wspdavg"], 33)
        self.assertEqual(fields["rainrate"], 0)
        self.assertEqual(fields["uvi"], 45)
        self.assertEqual(fields["wspdhi"], 78)

    def test_computed_fields(self):
        """dew/chill/heat are computed and sent ×10; chill and heat equal the temperature where they don't apply."""
        fields = uc.convert_readings_to_weathercloud_fields(reading(m4097="20", m4098="50", m4105="5"))
        self.assertEqual(fields["dew"], 93)  # 9.3 °C
        self.assertEqual(fields["chill"], 200)
        self.assertEqual(fields["heat"], 200)

    def test_cold_and_hot_extremes(self):
        """Wind chill drops below the temperature in cold wind; heat index rises above it in hot, humid air."""
        cold = uc.convert_readings_to_weathercloud_fields(reading(m4097=-5, m4105=10))
        self.assertLess(cold["chill"], -50)
        hot = uc.convert_readings_to_weathercloud_fields(reading(m4097=32, m4098=70))
        self.assertGreater(hot["heat"], 320)

    def test_unparseable_values_are_left_out(self):
        """Missing, non-numeric and NaN values produce no field rather than an error."""
        fields = uc.convert_readings_to_weathercloud_fields(reading(m4097="n/a", m4098=float("nan"), m9999=1))
        self.assertEqual(fields, {})

    def test_daily_rain_from_tracker(self):
        """With a tracker and timestamp, `rain` is the rain since midnight ×10."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tracker = daily_rain_tracker.DailyRainTracker(os.path.join(tmpdir, "rain.json"))
            base_ms = 1_800_000_000_000
            uc.convert_readings_to_weathercloud_fields(reading(m4213=10.0), base_ms, tracker)
            fields = uc.convert_readings_to_weathercloud_fields(reading(m4213=12.5), base_ms + 60_000, tracker)
        self.assertEqual(fields["rain"], 25)

    def test_no_tracker_no_rain(self):
        """Without a tracker, 4213 produces no field."""
        self.assertNotIn("rain", uc.convert_readings_to_weathercloud_fields(reading(m4213=5)))


if __name__ == "__main__":
    unittest.main()
