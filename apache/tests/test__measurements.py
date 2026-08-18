import unittest

import testutil  # noqa: F401  (adds cgi-bin to sys.path)

import _measurements as measurements


class SortKeyTests(unittest.TestCase):
    def test_priority_measurements_sort_before_unlisted_ones(self):
        self.assertLess(measurements.sort_key("4097"), measurements.sort_key("9999"))

    def test_priority_order_matches_priority_list(self):
        self.assertLess(measurements.sort_key("4097"), measurements.sort_key("4098"))
        self.assertLess(measurements.sort_key("4098"), measurements.sort_key("4101"))

    def test_two_unlisted_ids_sort_by_id(self):
        self.assertLess(measurements.sort_key("1000"), measurements.sort_key("2000"))


class DegreesToCompassTests(unittest.TestCase):
    def test_north(self):
        self.assertEqual(measurements.degrees_to_compass(0), "N")

    def test_east(self):
        self.assertEqual(measurements.degrees_to_compass(90), "E")

    def test_wraps_above_360(self):
        self.assertEqual(measurements.degrees_to_compass(360), "N")
        self.assertEqual(measurements.degrees_to_compass(370), "N")

    def test_rounds_to_nearest_point(self):
        # 348.75-360 and 0-11.25 both round to N; 11.26 should be NNE-ward.
        self.assertEqual(measurements.degrees_to_compass(11), "N")
        self.assertEqual(measurements.degrees_to_compass(23), "NNE")

    def test_accepts_numeric_strings(self):
        self.assertEqual(measurements.degrees_to_compass("180"), "S")

    def test_none_or_unparseable_returns_none(self):
        self.assertIsNone(measurements.degrees_to_compass(None))
        self.assertIsNone(measurements.degrees_to_compass("not-a-number"))


class UvRiskTierTests(unittest.TestCase):
    def test_low(self):
        self.assertEqual(measurements.uv_risk_tier(0), ("good", "Low"))
        self.assertEqual(measurements.uv_risk_tier(2.9), ("good", "Low"))

    def test_moderate(self):
        self.assertEqual(measurements.uv_risk_tier(3), ("warning", "Moderate"))
        self.assertEqual(measurements.uv_risk_tier(5.9), ("warning", "Moderate"))

    def test_high(self):
        self.assertEqual(measurements.uv_risk_tier(6), ("serious", "High"))
        self.assertEqual(measurements.uv_risk_tier(7.9), ("serious", "High"))

    def test_very_high(self):
        self.assertEqual(measurements.uv_risk_tier(8), ("critical", "Very High"))
        self.assertEqual(measurements.uv_risk_tier(10.9), ("critical", "Very High"))

    def test_extreme(self):
        self.assertEqual(measurements.uv_risk_tier(11), ("critical", "Extreme"))
        self.assertEqual(measurements.uv_risk_tier(20), ("critical", "Extreme"))

    def test_unparseable_returns_none(self):
        self.assertIsNone(measurements.uv_risk_tier(None))
        self.assertIsNone(measurements.uv_risk_tier("bad"))


class MeasurementLabelsTests(unittest.TestCase):
    def test_every_priority_id_has_a_label(self):
        for measurement_id in measurements._PRIORITY:
            self.assertIn(measurement_id, measurements.MEASUREMENT_LABELS)

    def test_air_temperature_label(self):
        self.assertEqual(measurements.MEASUREMENT_LABELS["4097"], ("Air Temperature", "°C"))


if __name__ == "__main__":
    unittest.main()
