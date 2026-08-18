import unittest

import testutil  # noqa: F401

import unit_conversion as uc


class AsFloatTests(unittest.TestCase):
    def test_accepts_numeric_string(self):
        self.assertEqual(uc.as_float("12.5"), 12.5)

    def test_rejects_garbage(self):
        self.assertIsNone(uc.as_float("nope"))


class ConverterTests(unittest.TestCase):
    def test_celsius_to_fahrenheit_int_rounds(self):
        self.assertEqual(uc.celsius_to_fahrenheit_int(0), 32)
        self.assertEqual(uc.celsius_to_fahrenheit_int(25), 77)

    def test_celsius_to_fahrenheit_int_unparseable(self):
        self.assertIsNone(uc.celsius_to_fahrenheit_int("bad"))

    def test_mps_to_mph_int_rounds(self):
        self.assertEqual(uc.mps_to_mph_int(10), round(10 * 2.236936))

    def test_pascals_to_tenths_hpa(self):
        self.assertEqual(uc.pascals_to_tenths_hpa(101320), 10132)

    def test_mm_to_hundredths_inch(self):
        self.assertEqual(uc.mm_to_hundredths_inch(25.4), 100)

    def test_bearing_int_normalizes_and_rounds(self):
        self.assertEqual(uc.bearing_int(370), 10)
        self.assertEqual(uc.bearing_int(-10), 350)

    def test_humidity_int_rounds(self):
        self.assertEqual(uc.humidity_int(55.6), 56)

    def test_humidity_int_unparseable(self):
        self.assertIsNone(uc.humidity_int(None))


class ConvertReadingsToAprsFieldsTests(unittest.TestCase):
    def _channel(self, measurement_id, value):
        return {"points": [{"measurement_id": measurement_id, "measurement_value": value, "time": "t"}]}

    def test_maps_known_measurements(self):
        data = [self._channel("4097", 20), self._channel("4105", 5)]
        fields = uc.convert_readings_to_aprs_fields(data)
        self.assertEqual(fields["temp_f"], 68)
        self.assertEqual(fields["wind_speed_mph"], round(5 * 2.236936))

    def test_uv_index_and_light_are_never_mapped(self):
        data = [self._channel("4190", 5), self._channel("4099", 500)]
        self.assertEqual(uc.convert_readings_to_aprs_fields(data), {})

    def test_unparseable_value_is_omitted(self):
        data = [self._channel("4097", "not-a-number")]
        self.assertNotIn("temp_f", uc.convert_readings_to_aprs_fields(data))

    def test_empty_data_returns_empty_fields(self):
        self.assertEqual(uc.convert_readings_to_aprs_fields([]), {})
        self.assertEqual(uc.convert_readings_to_aprs_fields(None), {})

    def test_last_point_wins_when_channel_has_multiple_points(self):
        channel = {"points": [
            {"measurement_id": "4098", "measurement_value": 10, "time": "t1"},
            {"measurement_id": "4098", "measurement_value": 90, "time": "t2"},
        ]}
        fields = uc.convert_readings_to_aprs_fields([channel])
        self.assertEqual(fields["humidity_pct"], 90)


if __name__ == "__main__":
    unittest.main()
