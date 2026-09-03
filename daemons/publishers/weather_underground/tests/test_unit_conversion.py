"""Tests for daemons/publishers/weather_underground/src/unit_conversion.py.

Covers as_float()'s coercion, each raw converter (Celsius->Fahrenheit,
m/s->mph, Pa->inHg, mm->inches, bearing normalization, numeric
passthrough), the Magnus-Tetens dew-point formulas, and
convert_readings_to_pws_fields()'s end-to-end mapping — known/unmapped
measurements, unparseable values, the computed dewptf field's
availability, empty input, and last-point-wins behavior within a
channel.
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
        """A non-numeric string or None must coerce to None."""
        self.assertIsNone(uc.as_float("nope"))
        self.assertIsNone(uc.as_float(None))


class ConverterTests(unittest.TestCase):
    """Unit tests for the individual unit converters."""

    def test_celsius_to_fahrenheit(self):
        """Celsius values must convert to Fahrenheit using the standard formula."""
        self.assertEqual(uc.celsius_to_fahrenheit(0), 32.0)
        self.assertEqual(uc.celsius_to_fahrenheit(100), 212.0)

    def test_celsius_to_fahrenheit_unparseable(self):
        """A non-numeric input must return None rather than raising."""
        self.assertIsNone(uc.celsius_to_fahrenheit("bad"))

    def test_mps_to_mph(self):
        """1 m/s must convert to 2.2 mph (rounded)."""
        self.assertEqual(uc.mps_to_mph(1), 2.2)

    def test_pascals_to_inhg(self):
        """101325 Pa (1 standard atmosphere) must convert to approximately 29.92 inHg."""
        self.assertAlmostEqual(uc.pascals_to_inhg(101325), 29.92, places=1)

    def test_mm_to_inches(self):
        """25.4 mm must convert to approximately 1.0 inch."""
        self.assertAlmostEqual(uc.mm_to_inches(25.4), 1.0, places=2)

    def test_bearing_passthrough_normalizes_range(self):
        """A bearing outside [0, 360) must be normalized into that range."""
        self.assertEqual(uc.bearing_passthrough(370), 10.0)
        self.assertEqual(uc.bearing_passthrough(-10), 350.0)

    def test_bearing_passthrough_unparseable(self):
        """A non-numeric input must return None rather than raising."""
        self.assertIsNone(uc.bearing_passthrough("bad"))

    def test_numeric_passthrough(self):
        """A numeric string must coerce to its float value, passed through unconverted."""
        self.assertEqual(uc.numeric_passthrough("55"), 55.0)


class DewpointTests(unittest.TestCase):
    """Unit tests for unit_conversion.dewpoint_celsius()/dewpoint_fahrenheit()."""

    def test_typical_values(self):
        """20°C at 50% relative humidity must compute a dew point around 9.3°C (Magnus-Tetens)."""
        # 20C, 50% RH -> dew point roughly 9.3C
        dp = uc.dewpoint_celsius(20, 50)
        self.assertAlmostEqual(dp, 9.3, delta=0.2)

    def test_zero_or_negative_humidity_returns_none(self):
        """A zero or negative relative-humidity value must return None (the formula is undefined there)."""
        self.assertIsNone(uc.dewpoint_celsius(20, 0))
        self.assertIsNone(uc.dewpoint_celsius(20, -5))

    def test_missing_inputs_return_none(self):
        """A missing temperature or humidity input must return None rather than raising."""
        self.assertIsNone(uc.dewpoint_celsius(None, 50))
        self.assertIsNone(uc.dewpoint_celsius(20, None))

    def test_dewpoint_celsius_none_at_the_magnus_pole(self):
        """A temperature of exactly -237.7 degC zeroes the Magnus denominator; it must return None, not raise ZeroDivisionError."""
        self.assertIsNone(uc.dewpoint_celsius(-237.7, 50))

    def test_dewpoint_fahrenheit_none_at_the_magnus_pole(self):
        """The Fahrenheit wrapper must degrade the same way rather than propagating the division."""
        self.assertIsNone(uc.dewpoint_fahrenheit(-237.7, 50))

    def test_a_glitched_temperature_does_not_lose_the_other_fields(self):
        """One unusable temperature must not take the whole publish cycle down — every other convertible field still comes through."""
        data = [
            {"points": [{"measurement_id": "4097", "measurement_value": -237.7}]},
            {"points": [{"measurement_id": "4098", "measurement_value": 50}]},
            {"points": [{"measurement_id": "4101", "measurement_value": 101325}]},
        ]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertIn("humidity", fields)
        self.assertIn("baromin", fields)
        self.assertNotIn("dewptf", fields)

    def test_dewpoint_fahrenheit_converts_the_celsius_result(self):
        """dewpoint_fahrenheit() must equal celsius_to_fahrenheit() applied to dewpoint_celsius()'s result."""
        celsius = uc.dewpoint_celsius(20, 50)
        fahrenheit = uc.dewpoint_fahrenheit(20, 50)
        self.assertEqual(fahrenheit, uc.celsius_to_fahrenheit(celsius))

    def test_dewpoint_fahrenheit_none_when_uncomputable(self):
        """dewpoint_fahrenheit() must return None whenever the underlying Celsius computation would."""
        self.assertIsNone(uc.dewpoint_fahrenheit(20, 0))


class ConvertReadingsToPwsFieldsTests(unittest.TestCase):
    """Unit tests for unit_conversion.convert_readings_to_pws_fields()."""

    def _channel(self, measurement_id, value):
        """Build a one-point SenseCAP channel dict for the given measurement_id/value."""
        return {"points": [{"measurement_id": measurement_id, "measurement_value": value, "time": "t"}]}

    def test_maps_known_measurements(self):
        """Measurements with a registered PWS mapping must appear in the result, correctly converted."""
        data = [self._channel("4097", 20), self._channel("4105", 5)]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertEqual(fields["tempf"], 68.0)
        self.assertAlmostEqual(fields["windspeedmph"], 11.2, places=1)

    def test_unmapped_measurement_is_ignored(self):
        """A measurement with no PWS mapping (e.g. Light Intensity) must be silently omitted, not fabricated."""
        data = [self._channel("4099", 500)]  # Light Intensity: no PWS mapping
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertEqual(fields, {})

    def test_unparseable_value_is_omitted(self):
        """A non-numeric raw value must be omitted from the result rather than raising or including garbage."""
        data = [self._channel("4097", "not-a-number")]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertNotIn("tempf", fields)

    def test_dewptf_computed_when_both_temp_and_humidity_present(self):
        """With both Air Temperature and Air Humidity present, the computed dewptf field must be included."""
        data = [self._channel("4097", 20), self._channel("4098", 50)]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertIn("dewptf", fields)
        self.assertEqual(fields["dewptf"], uc.dewpoint_fahrenheit(20, 50))

    def test_dewptf_omitted_when_only_temperature_present(self):
        """With only Air Temperature present (no humidity), dewptf must be omitted rather than guessed."""
        data = [self._channel("4097", 20)]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertNotIn("dewptf", fields)

    def test_empty_data_returns_empty_fields(self):
        """Empty or None input data must return an empty fields dict rather than raising."""
        self.assertEqual(uc.convert_readings_to_pws_fields([]), {})
        self.assertEqual(uc.convert_readings_to_pws_fields(None), {})

    def test_dailyrainin_omitted_without_a_tracker(self):
        """With no daily_rain_tracker supplied, Rain Accumulation (4213) must not appear as dailyrainin."""
        data = [self._channel("4213", 143.2)]
        fields = uc.convert_readings_to_pws_fields(data, timestamp_ms=1_700_000_000_000)
        self.assertNotIn("dailyrainin", fields)

    def test_dailyrainin_omitted_without_a_timestamp(self):
        """With a tracker but no timestamp_ms, dailyrainin must be omitted rather than guessed."""
        tracker = mock.MagicMock()
        data = [self._channel("4213", 143.2)]
        fields = uc.convert_readings_to_pws_fields(data, daily_rain_tracker=tracker)
        self.assertNotIn("dailyrainin", fields)
        tracker.update.assert_not_called()

    def test_dailyrainin_comes_from_the_tracker_not_the_raw_value(self):
        """dailyrainin must be the tracker's derived local-midnight total (converted to inches), not the raw accumulation-since-reset value."""
        tracker = mock.MagicMock()
        tracker.update.return_value = 25.4  # mm -> exactly 1.0 inch
        data = [self._channel("4213", 999.0)]  # a large running total; must be ignored
        fields = uc.convert_readings_to_pws_fields(
            data, timestamp_ms=1_700_000_000_000, daily_rain_tracker=tracker
        )
        self.assertEqual(fields["dailyrainin"], 1.0)
        tracker.update.assert_called_once_with(999.0, 1_700_000_000_000)

    def test_dailyrainin_is_never_negative(self):
        """Even if the tracker somehow returned a negative total, dailyrainin must be clamped to 0.0."""
        tracker = mock.MagicMock()
        tracker.update.return_value = -5.0
        data = [self._channel("4213", 1.0)]
        fields = uc.convert_readings_to_pws_fields(
            data, timestamp_ms=1_700_000_000_000, daily_rain_tracker=tracker
        )
        self.assertEqual(fields["dailyrainin"], 0.0)

    def test_missing_rain_accumulation_measurement_omits_dailyrainin(self):
        """With no 4213 measurement in this reading, dailyrainin must be omitted and the tracker never consulted."""
        tracker = mock.MagicMock()
        data = [self._channel("4097", 20)]
        fields = uc.convert_readings_to_pws_fields(
            data, timestamp_ms=1_700_000_000_000, daily_rain_tracker=tracker
        )
        self.assertNotIn("dailyrainin", fields)
        tracker.update.assert_not_called()

    def test_last_point_wins_when_channel_has_multiple_points(self):
        """When a channel has multiple points for the same measurement, the last one in the list must win."""
        channel = {"points": [
            {"measurement_id": "4097", "measurement_value": 0, "time": "t1"},
            {"measurement_id": "4097", "measurement_value": 100, "time": "t2"},
        ]}
        fields = uc.convert_readings_to_pws_fields([channel])
        self.assertEqual(fields["tempf"], 212.0)


if __name__ == "__main__":
    unittest.main()
