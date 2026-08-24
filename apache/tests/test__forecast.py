"""Tests for apache/cgi-bin/_forecast.py.

Covers _condition_icon()'s keyword-matching precedence, format_hour_label()/
format_day_label()'s timezone-aware formatting and error handling,
_grid_urls()'s NWS /points response parsing, get_hourly_forecast()/
get_daily_forecast()'s period mapping/truncation/day-night pairing, and
_fetch_json()'s error handling and User-Agent header.
"""
import unittest
from unittest import mock

import testutil  # noqa: F401

import _forecast as forecast
from _common import ApiError

# A units selection that leaves every value exactly as NWS reported it
# (Fahrenheit/mph, matching temperatureUnit/windSpeed in every fixture
# below) — used by tests whose focus is period-mapping/truncation/
# day-night-pairing, not the conversion math itself (see
# ConvertForecastTemperatureTests/ConvertWindTextTests for that).
PASSTHROUGH_UNITS = {"temperature": "fahrenheit", "pressure": "inHg", "speed": "mph"}


class ConditionIconTests(unittest.TestCase):
    """Unit tests for _forecast._condition_icon()."""

    def test_thunderstorm_wins_over_everything(self):
        """"Thunderstorms" text must map to the "storm" icon."""
        self.assertEqual(forecast._condition_icon("Thunderstorms likely", True), "storm")

    def test_snow(self):
        """"Snow" text must map to the "snow" icon."""
        self.assertEqual(forecast._condition_icon("Snow showers", True), "snow")

    def test_rain(self):
        """"Rain" text must map to the "rain" icon."""
        self.assertEqual(forecast._condition_icon("Light rain", True), "rain")

    def test_fog(self):
        """"Fog" text must map to the "fog" icon."""
        self.assertEqual(forecast._condition_icon("Patchy fog", True), "fog")

    def test_cloudy_daytime_vs_nighttime(self):
        """"Cloudy" text must map to "cloud" by day and "cloud-moon" by night."""
        self.assertEqual(forecast._condition_icon("Cloudy", True), "cloud")
        self.assertEqual(forecast._condition_icon("Cloudy", False), "cloud-moon")

    def test_cloudy_wording_wins_over_partly_wording(self):
        # "Partly Cloudy" contains both "partly" and "cloudy" — the cloudy/
        # overcast check runs first, so it wins.
        """"Partly Cloudy" must resolve to "cloud" since the cloudy/overcast keyword check runs before the partly/mostly check."""
        self.assertEqual(forecast._condition_icon("Partly Cloudy", True), "cloud")

    def test_partly_sunny_daytime_vs_nighttime(self):
        """"Partly"/"Mostly" wording must map to "cloud-sun" by day and "cloud-moon" by night."""
        self.assertEqual(forecast._condition_icon("Partly Sunny", True), "cloud-sun")
        self.assertEqual(forecast._condition_icon("Mostly Clear", False), "cloud-moon")

    def test_clear_daytime_vs_nighttime(self):
        """Plain clear-sky text must map to "sun" by day and "moon" by night."""
        self.assertEqual(forecast._condition_icon("Sunny", True), "sun")
        self.assertEqual(forecast._condition_icon("Clear", False), "moon")

    def test_empty_text_falls_back_to_sun_or_moon(self):
        """None or empty forecast text must still resolve to the plain sun/moon fallback."""
        self.assertEqual(forecast._condition_icon(None, True), "sun")
        self.assertEqual(forecast._condition_icon("", False), "moon")

    def test_first_keyword_match_wins_over_later_ones(self):
        # "rain" and "storm" both appear; thunderstorm keywords are checked first.
        """When multiple keyword groups match, the earliest-checked group (thunderstorm) must win."""
        self.assertEqual(forecast._condition_icon("Thunderstorms with rain", True), "storm")


class FormatHourLabelTests(unittest.TestCase):
    """Unit tests for _forecast.format_hour_label()."""

    def test_formats_in_given_timezone(self):
        """A valid ISO timestamp must format as "HH:MM" in the requested timezone."""
        label = forecast.format_hour_label("2024-01-01T12:00:00+00:00", "UTC")
        self.assertEqual(label, "12:00")

    def test_unparseable_time_returns_dash(self):
        """An unparseable timestamp must return "—" rather than raising."""
        self.assertEqual(forecast.format_hour_label("not-a-time", "UTC"), "—")

    def test_bad_timezone_falls_back_to_utc(self):
        """An invalid/unknown timezone name must fall back to UTC rather than raising."""
        label = forecast.format_hour_label("2024-01-01T12:00:00+00:00", "Not/AZone")
        self.assertEqual(label, "12:00")


class FormatDayLabelTests(unittest.TestCase):
    """Unit tests for _forecast.format_day_label()."""

    def test_unparseable_time_returns_dash(self):
        """An unparseable timestamp must return "—" rather than raising."""
        self.assertEqual(forecast.format_day_label("garbage", "UTC"), "—")

    def test_far_future_date_uses_weekday_abbreviation(self):
        """A date beyond "today"/"tomorrow" must render as a 3-letter weekday abbreviation."""
        label = forecast.format_day_label("2099-01-01T00:00:00+00:00", "UTC")
        self.assertNotIn(label, ("Today", "Tomorrow", "—"))
        self.assertLessEqual(len(label), 3)


class GridUrlsTests(unittest.TestCase):
    """Unit tests for _forecast._grid_urls()."""

    def test_returns_forecast_and_hourly_urls(self):
        """A /points response with both URLs present must return them as a (forecast_url, hourly_url) tuple."""
        data = {"properties": {"forecast": "http://f", "forecastHourly": "http://h"}}
        with mock.patch.object(forecast, "_fetch_json", return_value=data):
            self.assertEqual(forecast._grid_urls(1.0, 2.0), ("http://f", "http://h"))

    def test_missing_urls_raises_api_error(self):
        """A /points response missing either forecast URL must raise ApiError with status 502."""
        with mock.patch.object(forecast, "_fetch_json", return_value={"properties": {}}):
            with self.assertRaises(ApiError) as ctx:
                forecast._grid_urls(1.0, 2.0)
        self.assertEqual(ctx.exception.status, 502)


class GetHourlyForecastTests(unittest.TestCase):
    """Unit tests for _forecast.get_hourly_forecast()."""

    def test_maps_periods_and_truncates_to_hours(self):
        """More periods than requested must be truncated to `hours`, and each mapped entry must carry the right icon/pop fields."""
        periods = [
            {
                "startTime": f"2024-01-01T{h:02d}:00:00+00:00",
                "temperature": 50 + h,
                "temperatureUnit": "F",
                "shortForecast": "Sunny",
                "isDaytime": True,
                "probabilityOfPrecipitation": {"value": 10},
                "windSpeed": "10 mph",
                "windDirection": "NW",
                "windGust": "20 mph",
            }
            for h in range(30)
        ]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_hourly_forecast(1.0, 2.0, PASSTHROUGH_UNITS, hours=24)
        self.assertEqual(len(result), 24)
        self.assertEqual(result[0]["icon_key"], "sun")
        self.assertEqual(result[0]["pop"], 10)
        self.assertEqual(result[0]["wind_speed"], "10 mph")
        self.assertEqual(result[0]["wind_direction"], "NW")
        self.assertEqual(result[0]["wind_gust"], "20 mph")

    def test_missing_wind_gust_is_none(self):
        """A period with no windGust field must map to wind_gust: None rather than raising."""
        periods = [{
            "startTime": "2024-01-01T00:00:00+00:00", "temperature": 50, "temperatureUnit": "F",
            "shortForecast": "Sunny", "isDaytime": True, "windSpeed": "2 mph", "windDirection": "NW",
        }]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_hourly_forecast(1.0, 2.0, PASSTHROUGH_UNITS, hours=1)
        self.assertIsNone(result[0]["wind_gust"])


class GetDailyForecastTests(unittest.TestCase):
    """Unit tests for _forecast.get_daily_forecast()."""

    def test_pairs_day_and_night_periods_by_date(self):
        """A day period and its matching night period must merge into one entry with both high and low set, wind sourced from the day period."""
        periods = [
            {"startTime": "2024-01-01T06:00:00+00:00", "temperature": 70, "temperatureUnit": "F",
             "shortForecast": "Sunny", "isDaytime": True,
             "windSpeed": "10 mph", "windDirection": "NW", "windGust": "20 mph"},
            {"startTime": "2024-01-01T18:00:00+00:00", "temperature": 50, "temperatureUnit": "F",
             "shortForecast": "Clear", "isDaytime": False,
             "windSpeed": "5 mph", "windDirection": "N"},
        ]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_daily_forecast(1.0, 2.0, PASSTHROUGH_UNITS, days=7)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["high"], 70)
        self.assertEqual(result[0]["low"], 50)
        self.assertEqual(result[0]["wind_speed"], "10 mph")
        self.assertEqual(result[0]["wind_direction"], "NW")
        self.assertEqual(result[0]["wind_gust"], "20 mph")

    def test_night_only_first_period_still_sets_icon(self):
        """When the very first period is a night period (e.g. "Tonight"), its icon/short_forecast/wind must still populate the bucket."""
        periods = [
            {"startTime": "2024-01-01T23:00:00+00:00", "temperature": 40, "temperatureUnit": "F",
             "shortForecast": "Clear", "isDaytime": False,
             "windSpeed": "5 mph", "windDirection": "N"},
        ]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_daily_forecast(1.0, 2.0, PASSTHROUGH_UNITS, days=7)
        self.assertEqual(result[0]["icon_key"], "moon")
        self.assertIsNone(result[0]["high"])
        self.assertEqual(result[0]["wind_speed"], "5 mph")
        self.assertEqual(result[0]["wind_direction"], "N")

    def test_truncates_to_days(self):
        """More calendar dates than requested must be truncated to `days`."""
        periods = [
            {"startTime": f"2024-01-{d:02d}T06:00:00+00:00", "temperature": 70, "temperatureUnit": "F",
             "shortForecast": "Sunny", "isDaytime": True}
            for d in range(1, 15)
        ]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_daily_forecast(1.0, 2.0, PASSTHROUGH_UNITS, days=7)
        self.assertEqual(len(result), 7)

    def test_temperature_and_wind_are_converted_per_units(self):
        """A non-passthrough units selection must convert both high/low and the wind text, and report the matching unit letter."""
        periods = [
            {"startTime": "2024-01-01T06:00:00+00:00", "temperature": 68, "temperatureUnit": "F",
             "shortForecast": "Sunny", "isDaytime": True, "windSpeed": "10 mph", "windDirection": "NW"},
        ]
        units = {"temperature": "celsius", "pressure": "inHg", "speed": "kph"}
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_daily_forecast(1.0, 2.0, units, days=7)
        self.assertEqual(result[0]["high"], 20)  # 68F -> 20C
        self.assertEqual(result[0]["unit"], "C")
        self.assertEqual(result[0]["wind_speed"], "16 km/h")  # 10mph -> ~16.1km/h, rounded


class ConvertForecastTemperatureTests(unittest.TestCase):
    """Unit tests for _forecast._convert_forecast_temperature()."""

    def test_fahrenheit_target_matches_nws_value(self):
        """Converting an NWS Fahrenheit reading to the Fahrenheit TemperatureUnit must round-trip to the same whole number."""
        value, unit = forecast._convert_forecast_temperature(68, "F", PASSTHROUGH_UNITS)
        self.assertEqual((value, unit), (68, "F"))

    def test_celsius_target_converts(self):
        """Converting an NWS Fahrenheit reading to the Celsius TemperatureUnit must use the standard formula, rounded to a whole degree."""
        units = {"temperature": "celsius", "pressure": "inHg", "speed": "knots"}
        value, unit = forecast._convert_forecast_temperature(68, "F", units)
        self.assertEqual((value, unit), (20, "C"))

    def test_none_value_returns_none_with_correct_unit_letter(self):
        """A None temperature must return (None, <unit letter>) rather than raising."""
        units = {"temperature": "celsius", "pressure": "inHg", "speed": "knots"}
        value, unit = forecast._convert_forecast_temperature(None, "F", units)
        self.assertIsNone(value)
        self.assertEqual(unit, "C")


class ConvertWindTextTests(unittest.TestCase):
    """Unit tests for _forecast._convert_wind_text()."""

    def test_mph_target_leaves_text_unchanged(self):
        """Choosing mph must return NWS's own text verbatim, avoiding a lossy mph->m/s->mph round-trip."""
        self.assertEqual(forecast._convert_wind_text("5 to 10 mph", PASSTHROUGH_UNITS), "5 to 10 mph")

    def test_single_value_converts(self):
        """A single "X mph" value must convert to the target unit's number and suffix."""
        units = {"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"}
        self.assertEqual(forecast._convert_wind_text("10 mph", units), "9 kn")

    def test_range_value_converts_both_numbers(self):
        """A "X to Y mph" range must have both numbers converted, keeping the "to"/unit shape."""
        units = {"temperature": "fahrenheit", "pressure": "inHg", "speed": "kph"}
        self.assertEqual(forecast._convert_wind_text("5 to 10 mph", units), "8 to 16 km/h")

    def test_falsy_text_passes_through(self):
        """None/empty text must pass through unchanged rather than raising."""
        units = {"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"}
        self.assertIsNone(forecast._convert_wind_text(None, units))
        self.assertEqual(forecast._convert_wind_text("", units), "")


class FetchJsonTests(unittest.TestCase):
    """Unit tests for _forecast._fetch_json()."""

    def test_http_error_raises_api_error(self):
        """An HTTPError from NWS must raise ApiError carrying that same upstream status code."""
        import urllib.error

        exc = urllib.error.HTTPError("http://x", 500, "err", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=exc):
            with self.assertRaises(ApiError) as ctx:
                forecast._fetch_json("http://x")
        self.assertEqual(ctx.exception.status, 500)

    def test_sends_user_agent(self):
        """Every request must include the module's `USER_AGENT` header, as NWS requires."""
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["ua"] = request.get_header("User-agent")
            return testutil.fake_urlopen(200, b"{}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            forecast._fetch_json("http://x")
        self.assertEqual(captured["ua"], forecast.USER_AGENT)


if __name__ == "__main__":
    unittest.main()
