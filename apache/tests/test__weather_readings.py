"""Tests for apache/cgi-bin/_weather_readings.py.

Covers the raw unit converters and as_float()/format_value() coercion,
the per-measurement display-string formatters (format_reading()) and
chart-value converter (convert_value()), fetch_current_readings()'s
success/error/unknown-measurement paths, latest_time()'s max-time
selection, and fetch_history()'s range validation, error propagation, and
successful conversion/sorting of chart points.
"""
import unittest
from unittest import mock

import testutil  # noqa: F401

import _weather_readings as wr


class ConverterTests(unittest.TestCase):
    """Unit tests for the raw unit converters and as_float()."""

    def test_celsius_to_fahrenheit(self):
        """Celsius values must convert to Fahrenheit using the standard formula."""
        self.assertEqual(wr.celsius_to_fahrenheit(0), 32.0)
        self.assertEqual(wr.celsius_to_fahrenheit(100), 212.0)
        self.assertEqual(wr.celsius_to_fahrenheit(20), 68.0)

    def test_celsius_to_fahrenheit_unparseable_is_none(self):
        """A non-numeric input must return None rather than raising."""
        self.assertIsNone(wr.celsius_to_fahrenheit(None))
        self.assertIsNone(wr.celsius_to_fahrenheit("nope"))

    def test_pascals_to_mmhg(self):
        """133322 Pa (1 standard atmosphere's mmHg-equivalent) must convert to 1000.0 mmHg."""
        self.assertEqual(wr.pascals_to_mmhg(133322), 1000.0)

    def test_mps_to_knots(self):
        """1 m/s must convert to 1.9 knots (rounded to 1 decimal place)."""
        self.assertEqual(wr.mps_to_knots(1), 1.9)

    def test_as_float_accepts_numeric_strings(self):
        """A numeric string must coerce to its float value."""
        self.assertEqual(wr.as_float("12.5"), 12.5)

    def test_as_float_rejects_garbage(self):
        """A non-numeric string or None must coerce to None."""
        self.assertIsNone(wr.as_float("abc"))
        self.assertIsNone(wr.as_float(None))


class FormatValueTests(unittest.TestCase):
    """Unit tests for _weather_readings.format_value()."""

    def test_float_uses_g_format(self):
        """A float value must format with trailing zeros trimmed (Python's %g-style formatting)."""
        self.assertEqual(wr.format_value(1.50), "1.5")
        self.assertEqual(wr.format_value(1.0), "1")

    def test_non_float_uses_str(self):
        """A non-float value must format via its plain str() representation."""
        self.assertEqual(wr.format_value("hello"), "hello")
        self.assertEqual(wr.format_value(5), "5")


class FormatTemperatureTests(unittest.TestCase):
    """Unit tests for _weather_readings.format_temperature_c()."""

    def test_shows_both_celsius_and_fahrenheit(self):
        """A valid Celsius value must render as the combined "X °C / Y °F" string."""
        self.assertEqual(wr.format_temperature_c(0, "°C"), "0 °C / 32 °F")

    def test_unparseable_falls_back_to_raw_value_and_unit(self):
        """A non-numeric value must fall back to "<value> <unit>" rather than raising."""
        self.assertEqual(wr.format_temperature_c(None, "°C"), "None °C")
        self.assertEqual(wr.format_temperature_c("x", "°C"), "x °C")


class FormatPressureTests(unittest.TestCase):
    """Unit tests for _weather_readings.format_pressure_pa_as_mmhg()."""

    def test_converts_to_mmhg(self):
        """A valid pascal value must render as the converted "X mmHg" string."""
        self.assertEqual(wr.format_pressure_pa_as_mmhg(133322, "Pa"), "1000 mmHg")

    def test_unparseable_falls_back(self):
        """A non-numeric value must fall back to "<value> <unit>" rather than raising."""
        self.assertEqual(wr.format_pressure_pa_as_mmhg("bad", "Pa"), "bad Pa")


class FormatSpeedTests(unittest.TestCase):
    """Unit tests for _weather_readings.format_speed_ms_as_knots()."""

    def test_converts_to_knots(self):
        """A valid m/s value must render as the converted "X kn" string."""
        self.assertEqual(wr.format_speed_ms_as_knots(1, "m/s"), "1.9 kn")

    def test_unparseable_falls_back(self):
        """A non-numeric value must fall back to "<value> <unit>" rather than raising."""
        self.assertEqual(wr.format_speed_ms_as_knots(None, "m/s"), "None m/s")


class FormatReadingTests(unittest.TestCase):
    """Unit tests for _weather_readings.format_reading()."""

    def test_uses_registered_formatter(self):
        """A measurement_id with a registered formatter (e.g. Air Temperature) must use it."""
        self.assertEqual(wr.format_reading("4097", 0, "°C"), "0 °C / 32 °F")

    def test_falls_back_to_generic_value_plus_unit(self):
        """A measurement_id with no registered formatter must fall back to "<value> <unit>"."""
        self.assertEqual(wr.format_reading("4098", 55, "%"), "55 %")

    def test_generic_fallback_strips_trailing_space_for_empty_unit(self):
        """The generic fallback must not leave a trailing space when the unit is empty."""
        self.assertEqual(wr.format_reading("4190", 3, ""), "3")


class ConvertValueTests(unittest.TestCase):
    """Unit tests for _weather_readings.convert_value()."""

    def test_known_measurement_converts(self):
        """A measurement_id with a registered converter must return the converted value and its display unit."""
        value, unit = wr.convert_value("4097", 0, "°C")
        self.assertEqual((value, unit), (32.0, "°F"))

    def test_unknown_measurement_passes_through_as_float(self):
        """A measurement_id with no registered converter must pass the value through as a float, keeping the fallback unit."""
        value, unit = wr.convert_value("4098", "55", "%")
        self.assertEqual((value, unit), (55.0, "%"))

    def test_converter_returning_none_falls_back_to_raw_as_float(self):
        """If the registered converter can't parse the raw value, the result must fall back to as_float(value) (None here) with the converted unit."""
        value, unit = wr.convert_value("4097", "bad", "°C")
        self.assertIsNone(value)
        self.assertEqual(unit, "°F")


class FetchCurrentReadingsTests(unittest.TestCase):
    """Unit tests for _weather_readings.fetch_current_readings()."""

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_non_200_status_is_reported_as_error(self):
        """A non-200 SenseCAP response must return empty readings, that status code, and an error message mentioning it."""
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(502, b"{}")):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI")
        self.assertEqual(readings, [])
        self.assertEqual(status, 502)
        self.assertIn("502", error)

    def test_sensecap_error_code_is_reported_with_200_status(self):
        """A SenseCAP application-level error (`code` != "0") must be reported with SenseCAP's own message but HTTP status 200 (the CGI call itself succeeded)."""
        body = b'{"code": "1001", "msg": "device not found"}'
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, body)):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI")
        self.assertEqual(readings, [])
        self.assertEqual(status, 200)
        self.assertEqual(error, "device not found")

    def test_successful_response_is_parsed_formatted_and_sorted(self):
        """Multiple channels' readings must be flattened, formatted, and sorted into the app's preferred display order."""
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
        """A measurement_id with no entry in MEASUREMENT_LABELS must fall back to a generic "Measurement <id>" label and empty unit."""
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
    """Unit tests for _weather_readings.latest_time()."""

    def test_returns_max_time(self):
        """The chronologically latest reading time must be returned."""
        readings = [{"time": "2024-01-01T00:00:00Z"}, {"time": "2024-06-01T00:00:00Z"}]
        self.assertEqual(wr.latest_time(readings), "2024-06-01T00:00:00Z")

    def test_empty_list_returns_none(self):
        """An empty readings list must return None."""
        self.assertIsNone(wr.latest_time([]))

    def test_falsy_times_are_ignored(self):
        """A reading with a falsy (None) time must be excluded from the max calculation."""
        readings = [{"time": None}, {"time": "2024-01-01T00:00:00Z"}]
        self.assertEqual(wr.latest_time(readings), "2024-01-01T00:00:00Z")


class FetchHistoryTests(unittest.TestCase):
    """Unit tests for _weather_readings.fetch_history()."""

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_invalid_range_raises_400(self):
        """A `range_key` outside {24h, 7d, 30d} must raise ApiError with status 400."""
        with self.assertRaises(wr.common.ApiError) as ctx:
            wr.fetch_history(self._config(), "EUI", "4097", "bogus")
        self.assertEqual(ctx.exception.status, 400)

    def test_non_200_status_raises_api_error(self):
        """A non-200 SenseCAP response must raise ApiError with that same status."""
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(502, b"{}")):
            with self.assertRaises(wr.common.ApiError) as ctx:
                wr.fetch_history(self._config(), "EUI", "4097", "24h")
        self.assertEqual(ctx.exception.status, 502)

    def test_sensecap_error_code_raises_502(self):
        """A SenseCAP application-level error (`code` != "0") must raise ApiError (502) carrying SenseCAP's own message."""
        body = b'{"code": "1", "msg": "boom"}'
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)):
            with self.assertRaises(wr.common.ApiError) as ctx:
                wr.fetch_history(self._config(), "EUI", "4097", "24h")
        self.assertEqual(ctx.exception.status, 502)
        self.assertEqual(ctx.exception.message, "boom")

    def test_successful_response_converts_and_sorts_points(self):
        """Points must come back converted to the display unit and sorted ascending by time, regardless of the order SenseCAP returned them in."""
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
        """A measurement_id with no entry in MEASUREMENT_LABELS must fall back to a generic label, with values passed through unconverted."""
        body = b'{"code": "0", "data": {"list": [[[0, "9999"]], [[[5, "2024-01-01T00:00:00Z"]]]]}}'
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)):
            result = wr.fetch_history(self._config(), "EUI", "9999", "7d")
        self.assertEqual(result["label"], "Measurement 9999")
        self.assertEqual(result["points"], [[wr.parse_iso_to_epoch_ms("2024-01-01T00:00:00Z"), 5.0]])


if __name__ == "__main__":
    unittest.main()
