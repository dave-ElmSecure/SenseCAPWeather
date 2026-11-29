"""Tests for apache/cgi-bin/_weather_readings.py.

Covers the raw unit converters and as_float()/format_value() coercion,
the units-aware display-string formatter (format_reading()) and
chart-value converter (convert_value()), fetch_current_readings()'s
success/error/unknown-measurement paths (including its rolling-24h Rain
Accumulation replacement), latest_time()'s max-time selection,
fetch_history()'s range validation, lead-in window, error propagation, and successful
conversion/sorting of chart points, rolling_rain_total_mm()'s delta-sum/
reset-handling/never-negative behavior, and _rain_last_24h_mm()'s
fetch-and-cache round trip.
"""
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import _cache as cache
import _weather_readings as wr

# Matches _unit_preferences.py's defaults (Fahrenheit/inHg/knots) — used
# throughout as the "nothing special selected" case, so these tests read
# the same way the old fixed-unit behavior used to.
DEFAULT_UNITS = {"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"}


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

    def test_pascals_to_inhg(self):
        """101325 Pa (1 standard atmosphere) must convert to the textbook 29.92 inHg."""
        self.assertEqual(wr.pascals_to_inhg(101325), 29.92)

    def test_pascals_to_mmhg(self):
        """101325 Pa (1 standard atmosphere) must convert to the textbook 760.0 mmHg."""
        self.assertAlmostEqual(wr.pascals_to_mmhg(101325), 760.0, places=1)

    def test_pascals_to_hpa(self):
        """101325 Pa (1 standard atmosphere) must convert to 1013.25 hPa, rounded per Python's round-half-to-even to 1013.2."""
        self.assertEqual(wr.pascals_to_hpa(101325), 1013.2)

    def test_mps_to_knots(self):
        """1 m/s must convert to 1.9 knots (rounded to 1 decimal place)."""
        self.assertEqual(wr.mps_to_knots(1), 1.9)

    def test_mps_to_mph(self):
        """1 m/s must convert to 2.2 mph (rounded to 1 decimal place)."""
        self.assertEqual(wr.mps_to_mph(1), 2.2)

    def test_mps_to_kph(self):
        """1 m/s must convert to the exact 3.6 km/h."""
        self.assertEqual(wr.mps_to_kph(1), 3.6)

    def test_mps_to_smoots_per_fortnight(self):
        """1 m/s must convert to 710777 smoots/fortnight (1 smoot = 1.7018 m, 1 fortnight = 1,209,600 s), rounded to the nearest whole smoot."""
        self.assertEqual(wr.mps_to_smoots_per_fortnight(1), 710777)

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


class FormatReadingTests(unittest.TestCase):
    """Unit tests for _weather_readings.format_reading(), across each unit category's choices."""

    def test_temperature_renders_selected_unit(self):
        """Air Temperature must render in whichever TemperatureUnit `units` names."""
        self.assertEqual(wr.format_reading("4097", 0, "°C", DEFAULT_UNITS), "32 °F")
        celsius_units = {**DEFAULT_UNITS, "temperature": "celsius"}
        self.assertEqual(wr.format_reading("4097", 0, "°C", celsius_units), "0 °C")

    def test_temperature_unparseable_falls_back_to_raw_value_and_unit(self):
        """A non-numeric temperature value must fall back to "<value> <unit>" rather than raising."""
        self.assertEqual(wr.format_reading("4097", None, "°C", DEFAULT_UNITS), "None °C")
        self.assertEqual(wr.format_reading("4097", "x", "°C", DEFAULT_UNITS), "x °C")

    def test_rain_renders_one_decimal_place(self):
        """Both rain measurements must always render with exactly one decimal place, whatever precision the raw figure carries."""
        # A rolling 24h total is a sum of 0.254 mm tipping-bucket
        # increments, which "%g" would render as "3.048".
        self.assertEqual(wr.format_reading("4213", 3.048, "mm", DEFAULT_UNITS), "3.0 mm")
        self.assertEqual(wr.format_reading("4113", 0.762, "mm/hour", DEFAULT_UNITS), "0.8 mm/hour")

    def test_whole_number_rain_keeps_its_decimal_place(self):
        """A whole-number rain figure must keep its decimal place rather than rendering bare."""
        self.assertEqual(wr.format_reading("4213", 0, "mm", DEFAULT_UNITS), "0.0 mm")
        self.assertEqual(wr.format_reading("4213", 12, "mm", DEFAULT_UNITS), "12.0 mm")

    def test_rain_unparseable_falls_back(self):
        """A non-numeric rain value must fall back to "<value> <unit>" rather than raising."""
        self.assertEqual(wr.format_reading("4213", None, "mm", DEFAULT_UNITS), "None mm")
        self.assertEqual(wr.format_reading("4213", "x", "mm", DEFAULT_UNITS), "x mm")

    def test_pressure_renders_selected_unit(self):
        """Barometric Pressure must render in whichever PressureUnit `units` names."""
        self.assertEqual(wr.format_reading("4101", 101325, "Pa", DEFAULT_UNITS), "29.92 inHg")
        hpa_units = {**DEFAULT_UNITS, "pressure": "hPa"}
        self.assertEqual(wr.format_reading("4101", 101325, "Pa", hpa_units), "1013.2 hPa")

    def test_pressure_unparseable_falls_back(self):
        """A non-numeric pressure value must fall back to "<value> <unit>" rather than raising."""
        self.assertEqual(wr.format_reading("4101", "bad", "Pa", DEFAULT_UNITS), "bad Pa")

    def test_wind_speed_renders_selected_unit(self):
        """Wind Speed/Peak Wind Gust must render in whichever SpeedUnit `units` names."""
        self.assertEqual(wr.format_reading("4105", 1, "m/s", DEFAULT_UNITS), "1.9 kn")
        self.assertEqual(wr.format_reading("4191", 1, "m/s", DEFAULT_UNITS), "1.9 kn")
        kph_units = {**DEFAULT_UNITS, "speed": "kph"}
        self.assertEqual(wr.format_reading("4105", 1, "m/s", kph_units), "3.6 km/h")
        smoots_units = {**DEFAULT_UNITS, "speed": "smootsPerFortnight"}
        self.assertEqual(wr.format_reading("4105", 1, "m/s", smoots_units), "710777 s/f")

    def test_wind_speed_unparseable_falls_back(self):
        """A non-numeric speed value must fall back to "<value> <unit>" rather than raising."""
        self.assertEqual(wr.format_reading("4105", None, "m/s", DEFAULT_UNITS), "None m/s")

    def test_falls_back_to_generic_value_plus_unit(self):
        """A measurement_id with no registered unit category must fall back to "<value> <unit>"."""
        self.assertEqual(wr.format_reading("4098", 55, "%", DEFAULT_UNITS), "55 %")

    def test_generic_fallback_strips_trailing_space_for_empty_unit(self):
        """The generic fallback must not leave a trailing space when the unit is empty."""
        self.assertEqual(wr.format_reading("4190", 3, "", DEFAULT_UNITS), "3")


class ConvertValueTests(unittest.TestCase):
    """Unit tests for _weather_readings.convert_value()."""

    def test_known_measurement_converts(self):
        """A measurement_id with a registered category must return the converted value and its display unit."""
        value, unit = wr.convert_value("4097", 0, "°C", DEFAULT_UNITS)
        self.assertEqual((value, unit), (32.0, "°F"))

    def test_known_measurement_respects_units_choice(self):
        """The same measurement_id must convert differently depending on `units`."""
        value, unit = wr.convert_value("4101", 101325, "Pa", {**DEFAULT_UNITS, "pressure": "mmHg"})
        self.assertAlmostEqual(value, 760.0, places=1)
        self.assertEqual(unit, "mmHg")

    def test_unknown_measurement_passes_through_as_float(self):
        """A measurement_id with no registered category must pass the value through as a float, keeping the fallback unit."""
        value, unit = wr.convert_value("4098", "55", "%", DEFAULT_UNITS)
        self.assertEqual((value, unit), (55.0, "%"))

    def test_converter_returning_none_falls_back_to_raw_as_float(self):
        """If the registered converter can't parse the raw value, the result must fall back to as_float(value) (None here) with the converted unit."""
        value, unit = wr.convert_value("4097", "bad", "°C", DEFAULT_UNITS)
        self.assertIsNone(value)
        self.assertEqual(unit, "°F")


class FetchCurrentReadingsTests(unittest.TestCase):
    """Unit tests for _weather_readings.fetch_current_readings()."""

    def setUp(self):
        """Redirect the on-disk rain-total cache to a fresh temporary directory for the duration of each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        patcher = mock.patch.object(cache, "CACHE_DIR", self._tmpdir.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_non_200_status_is_reported_as_error(self):
        """A non-200 SenseCAP response must return empty readings, that status code, and an error message mentioning it."""
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(502, b"{}")):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI", DEFAULT_UNITS)
        self.assertEqual(readings, [])
        self.assertEqual(status, 502)
        self.assertIn("502", error)

    def test_sensecap_error_code_is_reported_with_200_status(self):
        """A SenseCAP application-level error (`code` != "0") must be reported with SenseCAP's own message but HTTP status 200 (the CGI call itself succeeded)."""
        body = b'{"code": "1001", "msg": "device not found"}'
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, body)):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI", DEFAULT_UNITS)
        self.assertEqual(readings, [])
        self.assertEqual(status, 200)
        self.assertEqual(error, "device not found")

    def test_successful_response_is_parsed_formatted_and_sorted(self):
        """Multiple channels' readings must be flattened, formatted (per `units`), and sorted into the app's preferred display order."""
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4105, "measurement_value": 2, "time": "2024-01-01T00:00:00Z"}]},'
            b'{"points": [{"measurement_id": 4097, "measurement_value": 0, "time": "2024-01-01T00:00:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, body)):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI", DEFAULT_UNITS)
        self.assertIsNone(error)
        self.assertEqual(status, 200)
        # Air Temperature (4097) sorts ahead of Wind Speed (4105) per _PRIORITY.
        self.assertEqual([r["measurement_id"] for r in readings], ["4097", "4105"])
        self.assertEqual(readings[0]["display"], "32 °F")
        self.assertEqual(readings[1]["display"], "3.9 kn")

    def test_unknown_measurement_id_falls_back_to_generic_label(self):
        """A measurement_id with no entry in MEASUREMENT_LABELS must fall back to a generic "Measurement <id>" label and empty unit."""
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 9999, "measurement_value": 1, "time": "t"}]}'
            b"]}"
        )
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, body)):
            readings, _, _ = wr.fetch_current_readings(self._config(), "EUI", DEFAULT_UNITS)
        self.assertEqual(readings[0]["label"], "Measurement 9999")
        self.assertEqual(readings[0]["unit"], "")

    def _rain_history_body(self, values_ascending):
        """Build a fake list_telemetry_data response body for measurement 4213 from a list of raw values, one minute apart, ascending."""
        points = ",".join(
            f'[{v}, "2024-01-01T00:{i:02d}:00Z"]' for i, v in enumerate(values_ascending)
        )
        return (
            b'{"code": "0", "data": {"list": ['
            b'[[0, "4213"]],'
            + f'[[{points}]]'.encode("utf-8")
            + b"]}}"
        )

    def test_rain_accumulation_is_replaced_with_rolling_24h_total(self):
        """A 4213 reading in the latest-telemetry response must have its value/display replaced with the computed rolling 24h total, not SenseCAP's raw since-reset value."""
        latest_body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4213, "measurement_value": 999.0, "time": "2024-01-01T00:05:00Z"}]}'
            b"]}"
        )
        history_body = self._rain_history_body([100.0, 102.5, 105.0])  # 5.0mm total across the window
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, latest_body)), \
                mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, history_body)):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI", DEFAULT_UNITS)
        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertEqual(len(readings), 1)
        self.assertEqual(readings[0]["measurement_id"], "4213")
        self.assertEqual(readings[0]["value"], 5.0)
        # One decimal place, per RAIN_ONE_DECIMAL_MEASUREMENT_IDS — not the
        # bare "5 mm" format_value()'s "%g" would produce.
        self.assertEqual(readings[0]["display"], "5.0 mm")

    def test_rain_accumulation_is_omitted_when_the_history_fetch_fails(self):
        """If the extra list_telemetry_data fetch needed to compute the rolling total fails, the 4213 reading must be omitted entirely rather than showing the raw since-reset value."""
        latest_body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4213, "measurement_value": 999.0, "time": "2024-01-01T00:05:00Z"}]},'
            b'{"points": [{"measurement_id": 4097, "measurement_value": 20, "time": "2024-01-01T00:05:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, latest_body)), \
                mock.patch.object(wr.common, "fetch_sensecap", return_value=(502, b"{}")):
            readings, error, status = wr.fetch_current_readings(self._config(), "EUI", DEFAULT_UNITS)
        self.assertIsNone(error)
        self.assertEqual(status, 200)
        # The 4097 reading survives; the 4213 one is dropped rather than
        # shown with a misleading raw value.
        self.assertEqual([r["measurement_id"] for r in readings], ["4097"])

    def test_no_extra_fetch_when_rain_accumulation_is_absent(self):
        """When this cycle's reading has no 4213 measurement at all, the extra history fetch must never happen."""
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4097, "measurement_value": 20, "time": "t"}]}'
            b"]}"
        )
        with mock.patch.object(wr.common, "fetch_sensecap_cached", return_value=(200, body)), \
                mock.patch.object(wr.common, "fetch_sensecap") as fetch_sensecap:
            wr.fetch_current_readings(self._config(), "EUI", DEFAULT_UNITS)
        fetch_sensecap.assert_not_called()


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
            wr.fetch_history(self._config(), "EUI", "4097", "bogus", DEFAULT_UNITS)
        self.assertEqual(ctx.exception.status, 400)

    def test_non_200_status_raises_api_error(self):
        """A non-200 SenseCAP response must raise ApiError with that same status."""
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(502, b"{}")):
            with self.assertRaises(wr.common.ApiError) as ctx:
                wr.fetch_history(self._config(), "EUI", "4097", "24h", DEFAULT_UNITS)
        self.assertEqual(ctx.exception.status, 502)

    def test_sensecap_error_code_raises_502(self):
        """A SenseCAP application-level error (`code` != "0") must raise ApiError (502) carrying SenseCAP's own message."""
        body = b'{"code": "1", "msg": "boom"}'
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)):
            with self.assertRaises(wr.common.ApiError) as ctx:
                wr.fetch_history(self._config(), "EUI", "4097", "24h", DEFAULT_UNITS)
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
            result = wr.fetch_history(self._config(), "EUI", "4097", "24h", DEFAULT_UNITS)
        self.assertEqual(result["label"], "Air Temperature")
        self.assertEqual(result["unit"], "°F")
        # ascending time order, celsius->fahrenheit converted
        self.assertEqual(result["points"][0][1], 32.0)  # 0C -> 32F, earlier timestamp first
        self.assertEqual(result["points"][1][1], 50.0)  # 10C -> 50F

    def test_reports_correct_unit_even_with_no_points(self):
        """The response's `unit` must reflect `units`' choice even when there are zero points to derive it from."""
        body = b'{"code": "0", "data": {"list": [[[0, "4097"]], [[]]]}}'
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)):
            result = wr.fetch_history(self._config(), "EUI", "4097", "24h", {**DEFAULT_UNITS, "temperature": "celsius"})
        self.assertEqual(result["unit"], "°C")
        self.assertEqual(result["points"], [])

    def test_unknown_measurement_uses_fallback_label_and_unit(self):
        """A measurement_id with no entry in MEASUREMENT_LABELS must fall back to a generic label, with values passed through unconverted."""
        body = b'{"code": "0", "data": {"list": [[[0, "9999"]], [[[5, "2024-01-01T00:00:00Z"]]]]}}'
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)):
            result = wr.fetch_history(self._config(), "EUI", "9999", "7d", DEFAULT_UNITS)
        self.assertEqual(result["label"], "Measurement 9999")
        self.assertEqual(result["points"], [[wr.parse_iso_to_epoch_ms("2024-01-01T00:00:00Z"), 5.0]])


    def test_lead_in_widens_the_window_and_scales_the_limit(self):
        """`lead_in_ms` must extend the request's window backwards and scale `limit` by the same proportion, so the lead-in can't crowd out the range's own points."""
        body = b'{"code": "0", "data": {"list": [[[0, "4213"]], [[]]]}}'
        captured = {}

        def fake_fetch(endpoint, query, config):
            captured.update(query)
            return 200, body

        with mock.patch.object(wr.common, "fetch_sensecap", side_effect=fake_fetch):
            wr.fetch_history(self._config(), "EUI", "4213", "24h", DEFAULT_UNITS, lead_in_ms=wr.RAIN_TRAILING_WINDOW_MS)
        span_ms, limit = wr.HISTORY_RANGES["24h"]
        self.assertEqual(captured["time_end"] - captured["time_start"], span_ms + wr.RAIN_TRAILING_WINDOW_MS)
        self.assertEqual(captured["limit"], limit * 2)  # a 24h lead-in on a 24h range is twice the window




class RainTrailingTotalsTests(unittest.TestCase):
    """Unit tests for _weather_readings.rain_trailing_totals()."""

    # The worked example this chart shape was specified with: an
    # accumulator reading 1, 3, 3, 5, 10, 10, 10, 10, 11, 11, one reading
    # per hour. With a 3-hour trailing window, each point should report
    # its own value minus the value three readings back.
    EXAMPLE_VALUES = [1, 3, 3, 5, 10, 10, 10, 10, 11, 11]
    HOUR_MS = 3600 * 1000

    def _history(self, values=None):
        """Build a `fetch_history`-shaped dict from `values`, one reading per hour starting at epoch 0."""
        values = self.EXAMPLE_VALUES if values is None else values
        return {
            "label": "Rain (Last 24h)",
            "unit": "mm",
            "points": [[index * self.HOUR_MS, float(value)] for index, value in enumerate(values)],
        }

    def test_each_point_is_its_own_trailing_window_total(self):
        """Each returned value must be the rain that fell in the window ending at that point."""
        result = wr.rain_trailing_totals(self._history(), window_ms=3 * self.HOUR_MS, display_start_ms=3 * self.HOUR_MS)
        self.assertEqual([value for _, value in result["points"]], [4.0, 7.0, 7.0, 5.0, 0.0, 1.0, 1.0])

    def test_lead_in_points_are_used_but_not_returned(self):
        """Readings before `display_start_ms` must still count toward later points' windows without being returned themselves."""
        result = wr.rain_trailing_totals(self._history(), window_ms=3 * self.HOUR_MS, display_start_ms=8 * self.HOUR_MS)
        self.assertEqual(result["points"], [[8 * self.HOUR_MS, 1.0], [9 * self.HOUR_MS, 1.0]])

    def test_newest_point_matches_rolling_rain_total_over_the_same_window(self):
        """The newest point must agree with rolling_rain_total_mm() over that same window — that's what keeps the chart's last point equal to the tile."""
        result = wr.rain_trailing_totals(self._history(), window_ms=3 * self.HOUR_MS)
        self.assertEqual(result["points"][-1][1], wr.rolling_rain_total_mm([10, 11, 11]))

    def test_points_without_a_full_window_under_report(self):
        """A point without a full window behind it must report only what it can see, not the raw since-reset accumulator value."""
        result = wr.rain_trailing_totals(self._history(), window_ms=3 * self.HOUR_MS)
        self.assertEqual([value for _, value in result["points"]], [0.0, 2.0, 2.0, 4.0, 7.0, 7.0, 5.0, 0.0, 1.0, 1.0])

    def test_station_reset_inside_a_window_never_goes_negative(self):
        """A counter reset inside a window must count the post-reset reading whole rather than reporting negative rainfall."""
        result = wr.rain_trailing_totals(self._history([100, 120, 5, 6]), window_ms=2 * self.HOUR_MS)
        self.assertEqual([value for _, value in result["points"]], [0.0, 20.0, 25.0, 6.0])

    def test_label_and_unit_are_preserved(self):
        """The label/unit from the underlying fetch_history result must pass through unchanged."""
        result = wr.rain_trailing_totals(self._history())
        self.assertEqual(result["label"], "Rain (Last 24h)")
        self.assertEqual(result["unit"], "mm")

    def test_empty_history_returns_no_points(self):
        """An empty point list must produce an empty point list rather than failing."""
        self.assertEqual(wr.rain_trailing_totals(self._history([]))["points"], [])
        self.assertEqual(wr.rain_trailing_totals(self._history([]))["cumulative"], [])

    def test_cumulative_is_parallel_to_the_returned_points(self):
        """"cumulative" must have one entry per returned point, lead-in points excluded."""
        result = wr.rain_trailing_totals(self._history(), window_ms=3 * self.HOUR_MS, display_start_ms=3 * self.HOUR_MS)
        self.assertEqual(len(result["cumulative"]), len(result["points"]))

    def test_cumulative_differences_give_the_rain_between_two_points(self):
        """cumulative[j] - cumulative[i] must equal rolling_rain_total_mm() over the raw readings from i to j — what the chart's "Total" shows for a zoomed window."""
        raw = [1, 3, 3, 5, 10, 10, 10, 10, 11, 11]
        result = wr.rain_trailing_totals(self._history(raw), window_ms=3 * self.HOUR_MS, display_start_ms=2 * self.HOUR_MS)
        cumulative = result["cumulative"]  # returned points are raw[2:]
        self.assertEqual(cumulative[3] - cumulative[0], wr.rolling_rain_total_mm(raw[2:6]))
        self.assertEqual(cumulative[-1] - cumulative[0], wr.rolling_rain_total_mm(raw[2:]))

    def test_cumulative_survives_a_station_reset(self):
        """Across a counter reset, the cumulative difference must count the post-reset reading whole, never go negative."""
        result = wr.rain_trailing_totals(self._history([100, 120, 3]))
        self.assertEqual(result["cumulative"][-1] - result["cumulative"][0], 23.0)


class RollingRainTotalMmTests(unittest.TestCase):
    """Unit tests for _weather_readings.rolling_rain_total_mm()."""

    def test_sums_positive_deltas(self):
        """The total must be the sum of each consecutive (non-negative) increase in the series."""
        self.assertEqual(wr.rolling_rain_total_mm([100.0, 102.5, 105.0]), 5.0)

    def test_unchanged_values_add_nothing(self):
        """Consecutive equal values must contribute a zero delta."""
        self.assertEqual(wr.rolling_rain_total_mm([50.0, 50.0, 50.0]), 0.0)

    def test_a_drop_is_treated_as_a_station_reset_not_a_negative_delta(self):
        """A value lower than the one before it (a station counter reset) must add the whole post-reset value, not subtract."""
        # 20mm accumulated, then the counter resets and starts again at 3.
        self.assertEqual(wr.rolling_rain_total_mm([100.0, 120.0, 3.0]), 23.0)

    def test_fewer_than_two_points_returns_zero(self):
        """With zero or one point, there's no delta to compute yet, so the total must be 0.0."""
        self.assertEqual(wr.rolling_rain_total_mm([]), 0.0)
        self.assertEqual(wr.rolling_rain_total_mm([42.0]), 0.0)

    def test_result_is_never_negative(self):
        """The total must never be negative, however the series behaves."""
        self.assertGreaterEqual(wr.rolling_rain_total_mm([0.0, 0.0]), 0.0)


class ExtremesFromListPayloadTests(unittest.TestCase):
    """Unit tests for _weather_readings.extremes_from_list_payload()."""

    def test_computes_per_measurement_ranges(self):
        """Each measurement must get its min/max, merging two channels and skipping Wind Direction and Rain Accumulation."""
        payload = {"code": "0", "data": {"list": [
            [[1, "4097"], [1, "4104"], [1, "4213"], [1, 4101], [2, "4097"]],
            [
                [[20.5, "t"], [18.0, "t"], [22.0, "t"]],
                [[3, "t"], [358, "t"]],
                [[100, "t"], [105, "t"]],
                [[101325, "t"], ["bad", "t"]],
                [[25.0, "t"]],
            ],
        ]}}
        self.assertEqual(wr.extremes_from_list_payload(payload), {"4097": [18.0, 25.0], "4101": [101325.0, 101325.0]})

    def test_unexpected_shape_returns_empty(self):
        """Anything not shaped like a list_telemetry_data response must yield {} rather than raising."""
        self.assertEqual(wr.extremes_from_list_payload({"code": "0", "data": []}), {})
        self.assertEqual(wr.extremes_from_list_payload({"code": "0", "data": {"list": [[]]}}), {})
        self.assertEqual(wr.extremes_from_list_payload(None), {})


class FetchDailyExtremesTests(unittest.TestCase):
    """Unit tests for _weather_readings.fetch_daily_extremes()."""

    def setUp(self):
        """Redirect the on-disk cache to a fresh temporary directory for the duration of each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        patcher = mock.patch.object(cache, "CACHE_DIR", self._tmpdir.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _all_body(self):
        """A fake all-measurements list_telemetry_data response: Air Temperature ranging 10..14."""
        return b'{"code": "0", "data": {"list": [[[1, "4097"]], [[[12, "t"], [10, "t"], [14, "t"]]]]}}'

    def _rain_body(self):
        """A fake 4213 history: raw since-reset counter 5 -> 6 -> 8 over the last ~10 minutes (trailing totals 0, 1, 3)."""
        import time as _time
        now = _time.time()
        stamps = [_time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime(now - offset)) for offset in (600, 300, 60)]
        points = ",".join(f'[{v}, "{t}"]' for v, t in zip((5, 6, 8), stamps))
        return f'{{"code": "0", "data": {{"list": [[[1, "4213"]], [[{points}]]]}}}}'.encode("utf-8")

    def test_combines_all_measurement_and_rain_ranges_and_caches(self):
        """The first call must make both fetches and combine them; a second call must be served from cache."""
        def fake_fetch(endpoint, query, config):
            return 200, (self._rain_body() if "measurement_id" in query else self._all_body())

        with mock.patch.object(wr.common, "fetch_sensecap", side_effect=fake_fetch) as fetch_sensecap:
            first = wr.fetch_daily_extremes(dict(testutil.FAKE_CONFIG), "EUI")
            second = wr.fetch_daily_extremes(dict(testutil.FAKE_CONFIG), "EUI")
        self.assertEqual(first, {"4097": [10.0, 14.0], "4213": [0.0, 3.0]})
        # The summary carries the trends too (none here: the fixture's times don't parse).
        self.assertEqual(wr.fetch_daily_summary(dict(testutil.FAKE_CONFIG), "EUI")["trends"], {})
        self.assertEqual(second, first)
        self.assertEqual(fetch_sensecap.call_count, 2)
        all_query = fetch_sensecap.call_args_list[0].args[1]
        self.assertNotIn("measurement_id", all_query)
        self.assertEqual(all_query["limit"], wr.DAILY_EXTREMES_LIMIT)

    def test_rain_failure_still_returns_other_ranges(self):
        """If only the Rain Accumulation fetch fails, the other measurements' ranges must still be returned."""
        def fake_fetch(endpoint, query, config):
            return (502, b"{}") if "measurement_id" in query else (200, self._all_body())

        with mock.patch.object(wr.common, "fetch_sensecap", side_effect=fake_fetch):
            self.assertEqual(wr.fetch_daily_extremes(dict(testutil.FAKE_CONFIG), "EUI"), {"4097": [10.0, 14.0]})

    def test_all_measurements_failure_raises(self):
        """A failure of the main all-measurements request must raise ApiError for the caller to handle."""
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(502, b"{}")):
            with self.assertRaises(wr.common.ApiError):
                wr.fetch_daily_extremes(dict(testutil.FAKE_CONFIG), "EUI")


class TrendTests(unittest.TestCase):
    """Unit tests for the 3-hour trend helpers in _weather_readings."""

    HOUR = 3600 * 1000

    def test_trend_uses_reading_three_hours_before_newest(self):
        """The trend pairs the newest value with the one closest to 3 hours before it."""
        points = [(i * self.HOUR // 2, float(i)) for i in range(13)]  # every 30 min for 6 h
        self.assertEqual(wr.trend_from_points(points), [6.0, 12.0])

    def test_no_trend_without_history_within_tolerance(self):
        """Too little history, or only readings more than 45 min off the mark: no trend."""
        self.assertIsNone(wr.trend_from_points([]))
        self.assertIsNone(wr.trend_from_points([(0, 1.0), (2 * self.HOUR, 2.0)]))
        newest = (4 * self.HOUR, 10.0)
        self.assertEqual(wr.trend_from_points([(self.HOUR - 40 * 60000, 7.0), newest]), [7.0, 10.0])
        self.assertIsNone(wr.trend_from_points([(self.HOUR - 50 * 60000, 7.0), newest]))

    def test_trends_from_list_payload(self):
        """Only Air Temperature/Pressure get trends, from parsed ISO times."""
        payload = {"code": "0", "data": {"list": [
            [[1, "4097"], [1, "4101"], [1, "4098"]],
            [[[18.0, "2026-01-01T09:00:00.000Z"], [19.0, "2026-01-01T10:30:00.000Z"], [21.5, "2026-01-01T12:00:00.000Z"]],
             [[101500, "2026-01-01T12:00:00.000Z"]],
             [[50, "2026-01-01T09:00:00.000Z"], [60, "2026-01-01T12:00:00.000Z"]]],
        ]}}
        self.assertEqual(wr.trends_from_list_payload(payload), {"4097": [18.0, 21.5]})
        self.assertEqual(wr.trends_from_list_payload(None), {})

    def test_direction_and_format(self):
        """Steady thresholds apply; the text converts both ends before subtracting."""
        self.assertEqual(wr.trend_direction("4101", [101000, 101050]), "steady")
        self.assertEqual(wr.trend_direction("4101", [101000, 101200]), "rising")
        self.assertEqual(wr.trend_direction("4097", [20, 19.2]), "falling")
        units = {"temperature": "fahrenheit", "pressure": "hPa", "speed": "knots"}
        self.assertEqual(wr.format_trend("4101", [101000, 101120], "Pa", units), "+1.2 hPa in 3h")
        self.assertEqual(wr.format_trend("4097", [20, 18], "°C", units), "\u22123.6 °F in 3h")
        self.assertEqual(wr.format_trend("4101", [101325, 101325], "Pa", dict(units, pressure="inHg")), "0.00 inHg in 3h")


class FeelsLikeTests(unittest.TestCase):
    """Unit tests for _weather_readings.feels_like_c() (expected values from the NWS formulas, matching FeelsLikeTests.swift)."""

    def test_wind_chill_and_heat_index(self):
        """Wind chill when cold and windy; heat index when hot."""
        self.assertEqual(wr.feels_like_c(-10, 80, 10), -20.3)
        self.assertEqual(wr.feels_like_c(35, 50, 1), 40.7)
        self.assertEqual(wr.feels_like_c(30, 90, 2), 40.8)
        self.assertEqual(wr.feels_like_c(40, 10, 1), 36.7)

    def test_not_applicable(self):
        """Mild weather, too little wind, or missing data: None."""
        self.assertIsNone(wr.feels_like_c(20, 50, 5))
        self.assertIsNone(wr.feels_like_c(5, 90, 0.5))
        self.assertIsNone(wr.feels_like_c(35, None, 1))
        self.assertIsNone(wr.feels_like_c(None, 50, 1))


class RainLast24hMmTests(unittest.TestCase):
    """Unit tests for _weather_readings._rain_last_24h_mm()."""

    def setUp(self):
        """Redirect the on-disk cache to a fresh temporary directory for the duration of each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        patcher = mock.patch.object(cache, "CACHE_DIR", self._tmpdir.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def _history_body(self, values_ascending):
        """Build a fake list_telemetry_data response body for measurement 4213 from a list of raw values, one minute apart, ascending."""
        points = ",".join(
            f'[{v}, "2024-01-01T00:{i:02d}:00Z"]' for i, v in enumerate(values_ascending)
        )
        return (
            b'{"code": "0", "data": {"list": ['
            b'[[0, "4213"]],'
            + f'[[{points}]]'.encode("utf-8")
            + b"]}}"
        )

    def test_computes_and_caches_the_total(self):
        """The first call must fetch and compute the total; a second call must reuse the cached value without fetching again."""
        body = self._history_body([10.0, 12.0, 15.0])
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(200, body)) as fetch_sensecap:
            first = wr._rain_last_24h_mm(self._config(), "EUI", DEFAULT_UNITS)
            second = wr._rain_last_24h_mm(self._config(), "EUI", DEFAULT_UNITS)
        self.assertEqual(first, 5.0)
        self.assertEqual(second, 5.0)
        fetch_sensecap.assert_called_once()

    def test_propagates_fetch_history_failures(self):
        """A SenseCAP failure must propagate as ApiError rather than being swallowed here — the caller (fetch_current_readings) decides how to degrade."""
        with mock.patch.object(wr.common, "fetch_sensecap", return_value=(502, b"{}")):
            with self.assertRaises(wr.common.ApiError):
                wr._rain_last_24h_mm(self._config(), "EUI", DEFAULT_UNITS)


if __name__ == "__main__":
    unittest.main()
