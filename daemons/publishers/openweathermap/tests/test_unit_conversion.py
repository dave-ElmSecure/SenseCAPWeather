"""Tests for daemons/publishers/openweathermap/src/unit_conversion.py.

Covers each mapped field's unit and rounding, the computed dew point and
heat index (only above 80 °F), and tolerance of unparseable values.
"""
import unittest

import testutil  # noqa: F401

import unit_conversion as uc


def reading(**values):
    """A one-channel SenseCAP data array from m<measurement_id>=value keyword args."""
    return [{"points": [{"measurement_id": k[1:], "measurement_value": v} for k, v in values.items()]}]


class ConvertTests(unittest.TestCase):
    """Unit tests for convert_readings_to_owm_fields()."""

    def test_direct_fields(self):
        """Each measurement maps to its field in OWM's unit."""
        fields = uc.convert_readings_to_owm_fields(reading(
            m4097=21.43, m4098=55.6, m4101=101325, m4104=-10, m4105=3.27, m4113=-1, m4191=7.81, m4190=5,
        ))
        self.assertEqual(fields["temperature"], 21.4)
        self.assertEqual(fields["humidity"], 56)
        self.assertEqual(fields["pressure"], 1013.2)
        self.assertEqual(fields["wind_deg"], 350.0)
        self.assertEqual(fields["wind_speed"], 3.3)
        self.assertEqual(fields["rain_1h"], 0.0)
        self.assertEqual(fields["wind_gust"], 7.8)
        self.assertNotIn("uv", fields)

    def test_dew_point_always_heat_index_only_when_hot(self):
        """dew_point is sent whenever temperature and humidity are; heat_index only at or above 80 °F."""
        mild = uc.convert_readings_to_owm_fields(reading(m4097=20, m4098=50))
        self.assertEqual(mild["dew_point"], 9.3)
        self.assertNotIn("heat_index", mild)
        hot = uc.convert_readings_to_owm_fields(reading(m4097=32, m4098=70))
        self.assertGreater(hot["heat_index"], 32)

    def test_unparseable_values_are_left_out(self):
        """Non-numeric, NaN and unknown measurements produce no field."""
        self.assertEqual(uc.convert_readings_to_owm_fields(reading(m4097="x", m4098=float("inf"), m9=1)), {})


if __name__ == "__main__":
    unittest.main()
