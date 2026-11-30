"""Tests for apache/cgi-bin/_derived.py, against NWS tables and FAO-56 worked examples."""
import unittest

import testutil  # noqa: F401

import _derived as derived


class DerivedTests(unittest.TestCase):
    """Heat index, wind chill, degree days and ET₀."""

    def test_heat_index(self):
        """90 °F at 70 % RH is 106 °F (NWS table); below 80 °F there's none."""
        self.assertAlmostEqual(derived.heat_index_c(32.22, 70) * 9 / 5 + 32, 106, delta=1)
        self.assertIsNone(derived.heat_index_c(25, 90))
        self.assertIsNone(derived.heat_index_c(None, 50))

    def test_wind_chill(self):
        """20 °F with a 15 mph wind is 6 °F (NWS table); none above 50 °F or under 3 mph."""
        self.assertAlmostEqual(derived.wind_chill_c(-6.67, 15 / 2.236936) * 9 / 5 + 32, 6, delta=1)
        self.assertIsNone(derived.wind_chill_c(12, 10))
        self.assertIsNone(derived.wind_chill_c(0, 1))
        self.assertIsNone(derived.wind_chill_c(0, None))

    def test_degree_days(self):
        """A 5–15 °C day (mean 10) is 8.33 heating degree days; a hot day only cooling."""
        heating, cooling = derived.degree_days(5, 15)
        self.assertAlmostEqual(heating, 8.333, places=2)
        self.assertEqual(cooling, 0)
        heating, cooling = derived.degree_days(20, 30)
        self.assertEqual(heating, 0)
        self.assertAlmostEqual(cooling, 6.667, places=2)

    def test_extraterrestrial_radiation(self):
        """FAO-56 example 8: 20° S on 3 September (day 246) gets 32.2 MJ/m²/day; polar night gets 0."""
        self.assertAlmostEqual(derived.extraterrestrial_radiation(-20, 246), 32.2, delta=0.1)
        self.assertEqual(derived.extraterrestrial_radiation(80, 355), 0)

    def test_hargreaves(self):
        """FAO-56 example 20 (45°43′ N, 15 July, 14.8–26.6 °C): 5.0 mm/day."""
        self.assertAlmostEqual(derived.hargreaves_et0(14.8, 26.6, 45.72, 196), 5.0, delta=0.1)
        self.assertEqual(derived.hargreaves_et0(10, 10, 45, 196), 0)


if __name__ == "__main__":
    unittest.main()
