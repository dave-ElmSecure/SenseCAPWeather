"""Tests for daemons/publishers/cwop/src/unit_conversion.py.

Covers as_float()'s coercion, each raw APRS-field converter
(Celsius->Fahrenheit-int, m/s->mph-int, Pa->tenths-hPa,
mm->hundredths-inch, bearing rounding, humidity rounding/edge cases),
and convert_readings_to_aprs_fields()'s end-to-end mapping — known/
never-mapped measurements, unparseable values, empty input, and
last-point-wins behavior within a channel.
"""
import unittest
from unittest import mock

import testutil  # noqa: F401

import unit_conversion as uc


class AsFloatTests(unittest.TestCase):
    """Unit tests for unit_conversion.as_float()."""

    def test_accepts_numeric_string(self):
        """A numeric string must coerce to its float value."""
        self.assertEqual(uc.as_float("12.5"), 12.5)

    def test_rejects_garbage(self):
        """A non-numeric string must coerce to None."""
        self.assertIsNone(uc.as_float("nope"))


class ConverterTests(unittest.TestCase):
    """Unit tests for the individual APRS-field converters."""

    def test_celsius_to_fahrenheit_int_rounds(self):
        """Celsius values must convert to a rounded integer Fahrenheit value."""
        self.assertEqual(uc.celsius_to_fahrenheit_int(0), 32)
        self.assertEqual(uc.celsius_to_fahrenheit_int(25), 77)

    def test_celsius_to_fahrenheit_int_unparseable(self):
        """A non-numeric input must return None rather than raising."""
        self.assertIsNone(uc.celsius_to_fahrenheit_int("bad"))

    def test_mps_to_mph_int_rounds(self):
        """10 m/s must convert to a rounded integer mph value using the standard conversion factor."""
        self.assertEqual(uc.mps_to_mph_int(10), round(10 * 2.236936))

    def test_pascals_to_tenths_hpa(self):
        """101320 Pa must convert to 10132 tenths-of-a-hPa (APRS's pressure field unit)."""
        self.assertEqual(uc.pascals_to_tenths_hpa(101320), 10132)

    def test_mm_to_hundredths_inch(self):
        """25.4 mm must convert to 100 hundredths-of-an-inch (APRS's rainfall field unit)."""
        self.assertEqual(uc.mm_to_hundredths_inch(25.4), 100)

    def test_bearing_int_normalizes_and_rounds(self):
        """A bearing outside [0, 360) must be normalized into that range and rounded to an integer."""
        self.assertEqual(uc.bearing_int(370), 10)
        self.assertEqual(uc.bearing_int(-10), 350)

    def test_humidity_int_rounds(self):
        """A humidity percentage must round to the nearest integer."""
        self.assertEqual(uc.humidity_int(55.6), 56)

    def test_humidity_int_unparseable(self):
        """A None input must return None rather than raising."""
        self.assertIsNone(uc.humidity_int(None))


class ConvertReadingsToAprsFieldsTests(unittest.TestCase):
    """Unit tests for unit_conversion.convert_readings_to_aprs_fields()."""

    def _channel(self, measurement_id, value):
        """Build a one-point SenseCAP channel dict for the given measurement_id/value."""
        return {"points": [{"measurement_id": measurement_id, "measurement_value": value, "time": "t"}]}

    def test_maps_known_measurements(self):
        """Measurements with a registered APRS mapping must appear in the result, correctly converted."""
        data = [self._channel("4097", 20), self._channel("4105", 5)]
        fields = uc.convert_readings_to_aprs_fields(data)
        self.assertEqual(fields["temp_f"], 68)
        self.assertEqual(fields["wind_speed_mph"], round(5 * 2.236936))

    def test_uv_index_and_light_are_never_mapped(self):
        """UV Index and Light Intensity have no APRS field equivalent and must never appear in the result."""
        data = [self._channel("4190", 5), self._channel("4099", 500)]
        self.assertEqual(uc.convert_readings_to_aprs_fields(data), {})

    def test_unparseable_value_is_omitted(self):
        """A non-numeric raw value must be omitted from the result rather than raising or including garbage."""
        data = [self._channel("4097", "not-a-number")]
        self.assertNotIn("temp_f", uc.convert_readings_to_aprs_fields(data))

    def test_empty_data_returns_empty_fields(self):
        """Empty or None input data must return an empty fields dict rather than raising."""
        self.assertEqual(uc.convert_readings_to_aprs_fields([]), {})
        self.assertEqual(uc.convert_readings_to_aprs_fields(None), {})

    def test_rain_fields_omitted_without_a_tracker(self):
        """With no rain_tracker supplied, Rain Accumulation (4213) must not appear as P or p."""
        data = [self._channel("4213", 143.2)]
        fields = uc.convert_readings_to_aprs_fields(data, timestamp_ms=1_700_000_000_000)
        self.assertNotIn("rain_since_midnight_hundredths_in", fields)
        self.assertNotIn("rain_last_24h_hundredths_in", fields)

    def test_rain_fields_omitted_without_a_timestamp(self):
        """With a tracker but no timestamp_ms, both rain fields must be omitted rather than guessed."""
        tracker = mock.MagicMock()
        data = [self._channel("4213", 143.2)]
        fields = uc.convert_readings_to_aprs_fields(data, rain_tracker=tracker)
        self.assertNotIn("rain_since_midnight_hundredths_in", fields)
        self.assertNotIn("rain_last_24h_hundredths_in", fields)
        tracker.update.assert_not_called()

    def test_rain_fields_come_from_the_tracker_not_the_raw_value(self):
        """P/p must be the tracker's derived totals (converted to hundredths of an inch), not the raw accumulation-since-reset value."""
        tracker = mock.MagicMock()
        tracker.update.return_value = (25.4, 12.7)  # mm -> exactly 100 / 50 hundredths-inch
        data = [self._channel("4213", 999.0)]  # a large running total; must be ignored
        fields = uc.convert_readings_to_aprs_fields(
            data, timestamp_ms=1_700_000_000_000, rain_tracker=tracker
        )
        self.assertEqual(fields["rain_since_midnight_hundredths_in"], 100)
        self.assertEqual(fields["rain_last_24h_hundredths_in"], 50)
        tracker.update.assert_called_once_with(999.0, 1_700_000_000_000)

    def test_rain_fields_are_never_negative(self):
        """Even if the tracker somehow returned negative totals, both fields must be clamped to 0."""
        tracker = mock.MagicMock()
        tracker.update.return_value = (-5.0, -1.0)
        data = [self._channel("4213", 1.0)]
        fields = uc.convert_readings_to_aprs_fields(
            data, timestamp_ms=1_700_000_000_000, rain_tracker=tracker
        )
        self.assertEqual(fields["rain_since_midnight_hundredths_in"], 0)
        self.assertEqual(fields["rain_last_24h_hundredths_in"], 0)

    def test_missing_rain_accumulation_measurement_omits_rain_fields(self):
        """With no 4213 measurement in this reading, both rain fields must be omitted and the tracker never consulted."""
        tracker = mock.MagicMock()
        data = [self._channel("4097", 20)]
        fields = uc.convert_readings_to_aprs_fields(
            data, timestamp_ms=1_700_000_000_000, rain_tracker=tracker
        )
        self.assertNotIn("rain_since_midnight_hundredths_in", fields)
        self.assertNotIn("rain_last_24h_hundredths_in", fields)
        tracker.update.assert_not_called()

    def test_last_point_wins_when_channel_has_multiple_points(self):
        """When a channel has multiple points for the same measurement, the last one in the list must win."""
        channel = {"points": [
            {"measurement_id": "4098", "measurement_value": 10, "time": "t1"},
            {"measurement_id": "4098", "measurement_value": 90, "time": "t2"},
        ]}
        fields = uc.convert_readings_to_aprs_fields([channel])
        self.assertEqual(fields["humidity_pct"], 90)


if __name__ == "__main__":
    unittest.main()
