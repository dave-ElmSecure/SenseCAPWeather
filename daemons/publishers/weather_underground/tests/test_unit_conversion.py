import unittest

import testutil  # noqa: F401

import unit_conversion as uc


class AsFloatTests(unittest.TestCase):
    def test_accepts_numeric_string(self):
        self.assertEqual(uc.as_float("12.5"), 12.5)

    def test_rejects_garbage(self):
        self.assertIsNone(uc.as_float("nope"))
        self.assertIsNone(uc.as_float(None))


class ConverterTests(unittest.TestCase):
    def test_celsius_to_fahrenheit(self):
        self.assertEqual(uc.celsius_to_fahrenheit(0), 32.0)
        self.assertEqual(uc.celsius_to_fahrenheit(100), 212.0)

    def test_celsius_to_fahrenheit_unparseable(self):
        self.assertIsNone(uc.celsius_to_fahrenheit("bad"))

    def test_mps_to_mph(self):
        self.assertEqual(uc.mps_to_mph(1), 2.2)

    def test_pascals_to_inhg(self):
        self.assertAlmostEqual(uc.pascals_to_inhg(101325), 29.92, places=1)

    def test_mm_to_inches(self):
        self.assertAlmostEqual(uc.mm_to_inches(25.4), 1.0, places=2)

    def test_bearing_passthrough_normalizes_range(self):
        self.assertEqual(uc.bearing_passthrough(370), 10.0)
        self.assertEqual(uc.bearing_passthrough(-10), 350.0)

    def test_bearing_passthrough_unparseable(self):
        self.assertIsNone(uc.bearing_passthrough("bad"))

    def test_numeric_passthrough(self):
        self.assertEqual(uc.numeric_passthrough("55"), 55.0)


class DewpointTests(unittest.TestCase):
    def test_typical_values(self):
        # 20C, 50% RH -> dew point roughly 9.3C
        dp = uc.dewpoint_celsius(20, 50)
        self.assertAlmostEqual(dp, 9.3, delta=0.2)

    def test_zero_or_negative_humidity_returns_none(self):
        self.assertIsNone(uc.dewpoint_celsius(20, 0))
        self.assertIsNone(uc.dewpoint_celsius(20, -5))

    def test_missing_inputs_return_none(self):
        self.assertIsNone(uc.dewpoint_celsius(None, 50))
        self.assertIsNone(uc.dewpoint_celsius(20, None))

    def test_dewpoint_fahrenheit_converts_the_celsius_result(self):
        celsius = uc.dewpoint_celsius(20, 50)
        fahrenheit = uc.dewpoint_fahrenheit(20, 50)
        self.assertEqual(fahrenheit, uc.celsius_to_fahrenheit(celsius))

    def test_dewpoint_fahrenheit_none_when_uncomputable(self):
        self.assertIsNone(uc.dewpoint_fahrenheit(20, 0))


class ConvertReadingsToPwsFieldsTests(unittest.TestCase):
    def _channel(self, measurement_id, value):
        return {"points": [{"measurement_id": measurement_id, "measurement_value": value, "time": "t"}]}

    def test_maps_known_measurements(self):
        data = [self._channel("4097", 20), self._channel("4105", 5)]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertEqual(fields["tempf"], 68.0)
        self.assertAlmostEqual(fields["windspeedmph"], 11.2, places=1)

    def test_unmapped_measurement_is_ignored(self):
        data = [self._channel("4099", 500)]  # Light Intensity: no PWS mapping
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertEqual(fields, {})

    def test_unparseable_value_is_omitted(self):
        data = [self._channel("4097", "not-a-number")]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertNotIn("tempf", fields)

    def test_dewptf_computed_when_both_temp_and_humidity_present(self):
        data = [self._channel("4097", 20), self._channel("4098", 50)]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertIn("dewptf", fields)
        self.assertEqual(fields["dewptf"], uc.dewpoint_fahrenheit(20, 50))

    def test_dewptf_omitted_when_only_temperature_present(self):
        data = [self._channel("4097", 20)]
        fields = uc.convert_readings_to_pws_fields(data)
        self.assertNotIn("dewptf", fields)

    def test_empty_data_returns_empty_fields(self):
        self.assertEqual(uc.convert_readings_to_pws_fields([]), {})
        self.assertEqual(uc.convert_readings_to_pws_fields(None), {})

    def test_last_point_wins_when_channel_has_multiple_points(self):
        channel = {"points": [
            {"measurement_id": "4097", "measurement_value": 0, "time": "t1"},
            {"measurement_id": "4097", "measurement_value": 100, "time": "t2"},
        ]}
        fields = uc.convert_readings_to_pws_fields([channel])
        self.assertEqual(fields["tempf"], 212.0)


if __name__ == "__main__":
    unittest.main()
