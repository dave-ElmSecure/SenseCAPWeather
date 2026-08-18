import unittest
from unittest import mock

import testutil  # noqa: F401

import _weather_readings as wr


class ConverterTests(unittest.TestCase):
    def test_celsius_to_fahrenheit(self):
        self.assertEqual(wr.celsius_to_fahrenheit(0), 32.0)
        self.assertEqual(wr.celsius_to_fahrenheit(100), 212.0)
        self.assertEqual(wr.celsius_to_fahrenheit(20), 68.0)

    def test_celsius_to_fahrenheit_unparseable_is_none(self):
        self.assertIsNone(wr.celsius_to_fahrenheit(None))
        self.assertIsNone(wr.celsius_to_fahrenheit("nope"))

    def test_pascals_to_mmhg(self):
        self.assertEqual(wr.pascals_to_mmhg(133322), 1000.0)

    def test_mps_to_knots(self):
        self.assertEqual(wr.mps_to_knots(1), 1.9)

    def test_as_float_accepts_numeric_strings(self):
        self.assertEqual(wr.as_float("12.5"), 12.5)

    def test_as_float_rejects_garbage(self):
        self.assertIsNone(wr.as_float("abc"))
        self.assertIsNone(wr.as_float(None))


class FormatValueTests(unittest.TestCase):
    def test_float_uses_g_format(self):
        self.assertEqual(wr.format_value(1.50), "1.5")
        self.assertEqual(wr.format_value(1.0), "1")

    def test_non_float_uses_str(self):
        self.assertEqual(wr.format_value("hello"), "hello")
        self.assertEqual(wr.format_value(5), "5")


class FormatTemperatureTests(unittest.TestCase):
    def test_shows_both_celsius_and_fahrenheit(self):
        self.assertEqual(wr.format_temperature_c(0, "°C"), "0 °C / 32 °F")

    def test_unparseable_falls_back_to_raw_value_and_unit(self):
        self.assertEqual(wr.format_temperature_c(None, "°C"), "None °C")
        self.assertEqual(wr.format_temperature_c("x", "°C"), "x °C")


class FormatPressureTests(unittest.TestCase):
    def test_converts_to_mmhg(self):
        self.assertEqual(wr.format_pressure_pa_as_mmhg(133322, "Pa"), "1000 mmHg")

    def test_unparseable_falls_back(self):
        self.assertEqual(wr.format_pressure_pa_as_mmhg("bad", "Pa"), "bad Pa")


class FormatSpeedTests(unittest.TestCase):
    def test_converts_to_knots(self):
        self.assertEqual(wr.format_speed_ms_as_knots(1, "m/s"), "1.9 kn")

    def test_unparseable_falls_back(self):
        self.assertEqual(wr.format_speed_ms_as_knots(None, "m/s"), "None m/s")


class FormatReadingTests(unittest.TestCase):
    def test_uses_registered_formatter(self):
        self.assertEqual(wr.format_reading("4097", 0, "°C"), "0 °C / 32 °F")

    def test_falls_back_to_generic_value_plus_unit(self):
        self.assertEqual(wr.format_reading("4098", 55, "%"), "55 %")

    def test_generic_fallback_strips_trailing_space_for_empty_unit(self):
        self.assertEqual(wr.format_reading("4190", 3, ""), "3")


class ConvertValueTests(unittest.TestCase):
    def test_known_measurement_converts(self):
        value, unit = wr.convert_value("4097", 0, "°C")
        self.assertEqual((value, unit), (32.0, "°F"))

    def test_unknown_measurement_passes_through_as_float(self):
        value, unit = wr.convert_value("4098", "55", "%")
        self.assertEqual((value, unit), (55.0, "%"))

    def test_converter_returning_none_falls_back_to_raw_as_float(self):
        value, unit = wr.convert_value("4097", "bad", "°C")
        self.assertIsNone(value)
        self.assertEqual(unit, "°F")


class FetchCurrentReadingsTests(unittest.TestCase):
    def _config(self):
        return dict(testutil.FAKE_CONFIG)

    def test_non_200_status_is_reported_as_error(self):
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(502, b"{}")):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI")
        self.assertEqual(readings, [])
        self.assertEqual(status, 502)
        self.assertIn("502", error)

    def test_sensecap_error_code_is_reported_with_200_status(self):
        body = b'{"code": "1001", "msg": "device not found"}'
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, body)):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI")
        self.assertEqual(readings, [])
        self.assertEqual(status, 200)
        self.assertEqual(error, "device not found")

    def test_successful_response_is_parsed_formatted_and_sorted(self):
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4105, "measurement_value": 2, "time": "2024-01-01T00:00:00Z"}]},'
            b'{"points": [{"measurement_id": 4097, "measurement_value": 0, "time": "2024-01-01T00:00:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, body)):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI")
        self.assertIsNone(error)
        self.assertEqual(status, 200)
        # Air Temperature (4097) sorts ahead of Wind Speed (4105) per _PRIORITY.
        self.assertEqual([r["measurement_id"] for r in readings], ["4097", "4105"])
        self.assertEqual(readings[0]["display"], "0 °C / 32 °F")
        self.assertEqual(readings[1]["display"], "3.9 kn")

    def test_unknown_measurement_id_falls_back_to_generic_label(self):
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 9999, "measurement_value": 1, "time": "t"}]}'
            b"]}"
        )
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, body)):
            readings, _, _ = wr.fetch_current_readings(self._config(), "EUI")
        self.assertEqual(readings[0]["label"], "Measurement 9999")
        self.assertEqual(readings[0]["unit"], "")


class LatestTimeTests(unittest.TestCase):
    def test_returns_max_time(self):
        readings = [{"time": "2024-01-01T00:00:00Z"}, {"time": "2024-06-01T00:00:00Z"}]
        self.assertEqual(wr.latest_time(readings), "2024-06-01T00:00:00Z")

    def test_empty_list_returns_none(self):
        self.assertIsNone(wr.latest_time([]))

    def test_falsy_times_are_ignored(self):
        readings = [{"time": None}, {"time": "2024-01-01T00:00:00Z"}]
        self.assertEqual(wr.latest_time(readings), "2024-01-01T00:00:00Z")


class FetchHistoryTests(unittest.TestCase):
    def _config(self):
        return dict(testutil.FAKE_CONFIG)

    def test_invalid_range_raises_400(self):
        with self.assertRaises(wr.common.ApiError) as ctx:
            wr.fetch_history(self._config(), "EUI", "4097", "bogus")
        self.assertEqual(ctx.exception.status, 400)

    def test_non_200_status_raises_api_error(self):
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(502, b"{}")):
            with self.assertRaises(wr.common.ApiError) as ctx:
                wr.fetch_history(self._config(), "EUI", "4097", "24h")
        self.assertEqual(ctx.exception.status, 502)

    def test_sensecap_error_code_raises_502(self):
        body = b'{"code": "1", "msg": "boom"}'
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)):
            with self.assertRaises(wr.common.ApiError) as ctx:
                wr.fetch_history(self._config(), "EUI", "4097", "24h")
        self.assertEqual(ctx.exception.status, 502)
        self.assertEqual(ctx.exception.message, "boom")

    def test_successful_response_converts_and_sorts_points(self):
        body = (
            b'{"code": "0", "data": {"list": ['
            b'[[0, "4097"]],'
            b'[[[10, "2024-01-01T00:02:00Z"], [0, "2024-01-01T00:00:00Z"]]]'
            b"]}}"
        )
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)):
            result = wr.fetch_history(self._config(), "EUI", "4097", "24h")
        self.assertEqual(result["label"], "Air Temperature")
        self.assertEqual(result["unit"], "°F")
        # ascending time order, celsius->fahrenheit converted
        self.assertEqual(result["points"][0][1], 32.0)  # 0C -> 32F, earlier timestamp first
        self.assertEqual(result["points"][1][1], 50.0)  # 10C -> 50F

    def test_unknown_measurement_uses_fallback_label_and_unit(self):
        body = b'{"code": "0", "data": {"list": [[[0, "9999"]], [[[5, "2024-01-01T00:00:00Z"]]]]}}'
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)):
            result = wr.fetch_history(self._config(), "EUI", "9999", "7d")
        self.assertEqual(result["label"], "Measurement 9999")
        self.assertEqual(result["points"], [[wr.parse_iso_to_epoch_ms("2024-01-01T00:00:00Z"), 5.0]])


if __name__ == "__main__":
    unittest.main()
