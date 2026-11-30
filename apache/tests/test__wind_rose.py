"""Tests for apache/cgi-bin/_wind_rose.py: pairing, binning and the SVG."""
import unittest

import testutil  # noqa: F401

import _wind_rose as rose


class WindRoseTests(unittest.TestCase):
    """pair_readings(), bin_pairs(), prevailing_sector() and render_svg()."""

    def test_pairing_uses_nearest_direction_within_tolerance(self):
        """Each speed takes the closest direction reading, if it's within a minute."""
        series = {"4104": [(0, 90.0), (300000, 180.0)], "4105": [(1000, 3.0), (299000, 5.0), (900000, 2.0)]}
        self.assertEqual(rose.pair_readings(series), [(90.0, 3.0), (180.0, 5.0)])

    def test_binning(self):
        """Sectors are centred on the compass points; calm readings go in the middle."""
        result = rose.bin_pairs([(359.0, 1.0), (11.0, 3.0), (12.0, 9.0), (180.0, 0.2)])
        self.assertEqual(result["sectors"][0], [1, 1, 0, 0, 0])
        self.assertEqual(result["sectors"][1], [0, 0, 0, 0, 1])
        self.assertEqual((result["calm"], result["total"]), (1, 4))
        self.assertEqual(rose.prevailing_sector(result), 0)
        self.assertIsNone(rose.prevailing_sector(rose.bin_pairs([(0, 0.1)])))

    def test_svg_has_a_wedge_per_filled_band(self):
        """One path per non-empty (sector, band), with a legend entry per band."""
        result = rose.bin_pairs([(0, 1.0), (0, 3.0), (90, 3.0)])
        svg = rose.render_svg(result, ["a", "b", "c", "d", "e"])
        self.assertEqual(svg.count("<path"), 3)
        self.assertEqual(svg.count("rose-key"), 5)


if __name__ == "__main__":
    unittest.main()
