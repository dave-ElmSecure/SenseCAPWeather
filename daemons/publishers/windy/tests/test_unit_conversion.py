"""Tests for daemons/publishers/windy/src/unit_conversion.py.

Covers the per-value converters (parsing, rounding, bearing normalization,
non-negative clamping), dewpoint_celsius()'s formula and guards, and
convert_readings_to_windy_fields()'s mapping, omission of unmapped and
unparseable measurements, and computed dew point.
"""
import unittest

import testutil  # noqa: F401

import unit_conversion as uc


def _reading(*pairs):
    """Builds a one-channel SenseCAP ``data`` array from (measurement_id, value) pairs."""
    return [{"points": [{"measurement_id": mid, "measurement_value": value} for mid, value in pairs]}]


class ConverterTests(unittest.TestCase):
    """Unit tests for the per-value converters."""

    def test_as_float_parses_numbers_and_strings(self):
        """Numbers and numeric strings parse; missing, non-numeric, and non-finite values become None."""
        self.assertEqual(uc.as_float("21.5"), 21.5)
        self.assertEqual(uc.as_float(3), 3.0)
        self.assertIsNone(uc.as_float(None))
        self.assertIsNone(uc.as_float("n/a"))
        self.assertIsNone(uc.as_float("nan"))

    def test_rounded(self):
        """rounded(n) parses and rounds to n decimal places."""
        self.assertEqual(uc.rounded(1)("21.46"), 21.5)
        self.assertEqual(uc.rounded(0)(101325.4), 101325.0)
        self.assertIsNone(uc.rounded(1)(None))

    def test_bearing_normalizes(self):
        """Bearings are reduced modulo 360."""
        self.assertEqual(uc.bearing(370), 10.0)
        self.assertEqual(uc.bearing(-90), 270.0)

    def test_non_negative_clamps(self):
        """A negative rainfall value is clamped to zero."""
        self.assertEqual(uc.non_negative(1)(-0.2), 0.0)
        self.assertEqual(uc.non_negative(1)(1.26), 1.3)


class DewpointTests(unittest.TestCase):
    """Unit tests for unit_conversion.dewpoint_celsius()."""

    def test_known_value(self):
        """20 °C at 50 % RH has a dew point of about 9.3 °C."""
        self.assertEqual(uc.dewpoint_celsius(20, 50), 9.3)

    def test_saturated_air_equals_temperature(self):
        """At 100 % RH the dew point equals the air temperature."""
        self.assertEqual(uc.dewpoint_celsius(15, 100), 15.0)

    def test_guards(self):
        """Missing inputs and zero humidity give None rather than raising."""
        self.assertIsNone(uc.dewpoint_celsius(None, 50))
        self.assertIsNone(uc.dewpoint_celsius(20, 0))
        self.assertIsNone(uc.dewpoint_celsius(-237.7, 50))


class ConvertReadingsTests(unittest.TestCase):
    """Unit tests for unit_conversion.convert_readings_to_windy_fields()."""

    def test_maps_every_measurement_in_native_units(self):
        """Each mapped measurement lands in its Windy field in SenseCAP's own (metric) unit, plus a computed dew point."""
        fields = uc.convert_readings_to_windy_fields(_reading(
            ("4097", 20), ("4098", 50), ("4101", 101325), ("4104", 180),
            ("4105", 3.2), ("4113", 0.4), ("4190", 5), ("4191", 7.9),
        ))
        self.assertEqual(fields, {
            "temp": 20.0, "humidity": 50.0, "pressure": 101325.0, "winddir": 180.0,
            "wind": 3.2, "precip": 0.4, "uv": 5.0, "gust": 7.9, "dewpoint": 9.3,
        })

    def test_unmapped_and_unparseable_are_omitted(self):
        """Light Intensity, Rain Accumulation, and unparseable values are left out."""
        fields = uc.convert_readings_to_windy_fields(_reading(
            ("4099", 1200), ("4213", 12.5), ("4105", "bad"), ("4097", 18),
        ))
        self.assertEqual(fields, {"temp": 18.0})

    def test_empty_data(self):
        """No data at all converts to no fields."""
        self.assertEqual(uc.convert_readings_to_windy_fields(None), {})
        self.assertEqual(uc.convert_readings_to_windy_fields([]), {})


if __name__ == "__main__":
    unittest.main()
