"""Tests for apache/cgi-bin/_measurements.py.

Covers sort_key()'s priority ordering, degrees_to_compass()'s bearing
classification (including wraparound and rounding at point boundaries),
uv_risk_tier()'s classification of the standard UV Index scale, and basic
sanity checks on the MEASUREMENT_LABELS table.
"""
import unittest

import testutil  # noqa: F401  (adds cgi-bin to sys.path)

import _measurements as measurements


class SortKeyTests(unittest.TestCase):
    """Unit tests for _measurements.sort_key()."""

    def test_priority_measurements_sort_before_unlisted_ones(self):
        """A measurement listed in `_PRIORITY` must sort before one that isn't."""
        self.assertLess(measurements.sort_key("4097"), measurements.sort_key("9999"))

    def test_priority_order_matches_priority_list(self):
        """Two prioritized measurements must sort in the same relative order as `_PRIORITY`."""
        self.assertLess(measurements.sort_key("4097"), measurements.sort_key("4098"))
        self.assertLess(measurements.sort_key("4098"), measurements.sort_key("4101"))

    def test_two_unlisted_ids_sort_by_id(self):
        """Two unprioritized measurements must sort by their raw measurement_id string."""
        self.assertLess(measurements.sort_key("1000"), measurements.sort_key("2000"))


class DegreesToCompassTests(unittest.TestCase):
    """Unit tests for _measurements.degrees_to_compass()."""

    def test_north(self):
        """0 degrees must map to "N"."""
        self.assertEqual(measurements.degrees_to_compass(0), "N")

    def test_east(self):
        """90 degrees must map to "E"."""
        self.assertEqual(measurements.degrees_to_compass(90), "E")

    def test_wraps_above_360(self):
        """360 and values above it must wrap back around to "N"."""
        self.assertEqual(measurements.degrees_to_compass(360), "N")
        self.assertEqual(measurements.degrees_to_compass(370), "N")

    def test_rounds_to_nearest_point(self):
        """A bearing must round to its nearest 22.5-degree compass point."""
        # 348.75-360 and 0-11.25 both round to N; 11.26 should be NNE-ward.
        self.assertEqual(measurements.degrees_to_compass(11), "N")
        self.assertEqual(measurements.degrees_to_compass(23), "NNE")

    def test_accepts_numeric_strings(self):
        """A numeric string bearing must be coerced and classified the same as a float."""
        self.assertEqual(measurements.degrees_to_compass("180"), "S")

    def test_none_or_unparseable_returns_none(self):
        """None or a non-numeric string must return None rather than raising."""
        self.assertIsNone(measurements.degrees_to_compass(None))
        self.assertIsNone(measurements.degrees_to_compass("not-a-number"))


class UvRiskTierTests(unittest.TestCase):
    """Unit tests for _measurements.uv_risk_tier()."""

    def test_low(self):
        """Values 0 up to (but not including) 3 must classify as ("good", "Low")."""
        self.assertEqual(measurements.uv_risk_tier(0), ("good", "Low"))
        self.assertEqual(measurements.uv_risk_tier(2.9), ("good", "Low"))

    def test_moderate(self):
        """Values 3 up to (but not including) 6 must classify as ("warning", "Moderate")."""
        self.assertEqual(measurements.uv_risk_tier(3), ("warning", "Moderate"))
        self.assertEqual(measurements.uv_risk_tier(5.9), ("warning", "Moderate"))

    def test_high(self):
        """Values 6 up to (but not including) 8 must classify as ("serious", "High")."""
        self.assertEqual(measurements.uv_risk_tier(6), ("serious", "High"))
        self.assertEqual(measurements.uv_risk_tier(7.9), ("serious", "High"))

    def test_very_high(self):
        """Values 8 up to (but not including) 11 must classify as ("critical", "Very High")."""
        self.assertEqual(measurements.uv_risk_tier(8), ("critical", "Very High"))
        self.assertEqual(measurements.uv_risk_tier(10.9), ("critical", "Very High"))

    def test_extreme(self):
        """Values 11 and above must classify as ("critical", "Extreme")."""
        self.assertEqual(measurements.uv_risk_tier(11), ("critical", "Extreme"))
        self.assertEqual(measurements.uv_risk_tier(20), ("critical", "Extreme"))

    def test_unparseable_returns_none(self):
        """None or a non-numeric string must return None rather than raising."""
        self.assertIsNone(measurements.uv_risk_tier(None))
        self.assertIsNone(measurements.uv_risk_tier("bad"))


class MeasurementLabelsTests(unittest.TestCase):
    """Sanity checks on the _measurements.MEASUREMENT_LABELS table."""

    def test_every_priority_id_has_a_label(self):
        """Every measurement_id in `_PRIORITY` must have a corresponding entry in `MEASUREMENT_LABELS`."""
        for measurement_id in measurements._PRIORITY:
            self.assertIn(measurement_id, measurements.MEASUREMENT_LABELS)

    def test_air_temperature_label(self):
        """Air Temperature (4097) must be labeled ("Air Temperature", "°C")."""
        self.assertEqual(measurements.MEASUREMENT_LABELS["4097"], ("Air Temperature", "°C"))


if __name__ == "__main__":
    unittest.main()
