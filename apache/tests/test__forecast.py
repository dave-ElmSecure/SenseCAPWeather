import unittest
from unittest import mock

import testutil  # noqa: F401

import _forecast as forecast
from _common import ApiError


class ConditionIconTests(unittest.TestCase):
    def test_thunderstorm_wins_over_everything(self):
        self.assertEqual(forecast._condition_icon("Thunderstorms likely", True), "storm")

    def test_snow(self):
        self.assertEqual(forecast._condition_icon("Snow showers", True), "snow")

    def test_rain(self):
        self.assertEqual(forecast._condition_icon("Light rain", True), "rain")

    def test_fog(self):
        self.assertEqual(forecast._condition_icon("Patchy fog", True), "fog")

    def test_cloudy_daytime_vs_nighttime(self):
        self.assertEqual(forecast._condition_icon("Cloudy", True), "cloud")
        self.assertEqual(forecast._condition_icon("Cloudy", False), "cloud-moon")

    def test_cloudy_wording_wins_over_partly_wording(self):
        # "Partly Cloudy" contains both "partly" and "cloudy" — the cloudy/
        # overcast check runs first, so it wins.
        self.assertEqual(forecast._condition_icon("Partly Cloudy", True), "cloud")

    def test_partly_sunny_daytime_vs_nighttime(self):
        self.assertEqual(forecast._condition_icon("Partly Sunny", True), "cloud-sun")
        self.assertEqual(forecast._condition_icon("Mostly Clear", False), "cloud-moon")

    def test_clear_daytime_vs_nighttime(self):
        self.assertEqual(forecast._condition_icon("Sunny", True), "sun")
        self.assertEqual(forecast._condition_icon("Clear", False), "moon")

    def test_empty_text_falls_back_to_sun_or_moon(self):
        self.assertEqual(forecast._condition_icon(None, True), "sun")
        self.assertEqual(forecast._condition_icon("", False), "moon")

    def test_first_keyword_match_wins_over_later_ones(self):
        # "rain" and "storm" both appear; thunderstorm keywords are checked first.
        self.assertEqual(forecast._condition_icon("Thunderstorms with rain", True), "storm")


class FormatHourLabelTests(unittest.TestCase):
    def test_formats_in_given_timezone(self):
        label = forecast.format_hour_label("2024-01-01T12:00:00+00:00", "UTC")
        self.assertEqual(label, "12:00")

    def test_unparseable_time_returns_dash(self):
        self.assertEqual(forecast.format_hour_label("not-a-time", "UTC"), "—")

    def test_bad_timezone_falls_back_to_utc(self):
        label = forecast.format_hour_label("2024-01-01T12:00:00+00:00", "Not/AZone")
        self.assertEqual(label, "12:00")


class FormatDayLabelTests(unittest.TestCase):
    def test_unparseable_time_returns_dash(self):
        self.assertEqual(forecast.format_day_label("garbage", "UTC"), "—")

    def test_far_future_date_uses_weekday_abbreviation(self):
        label = forecast.format_day_label("2099-01-01T00:00:00+00:00", "UTC")
        self.assertNotIn(label, ("Today", "Tomorrow", "—"))
        self.assertLessEqual(len(label), 3)


class GridUrlsTests(unittest.TestCase):
    def test_returns_forecast_and_hourly_urls(self):
        data = {"properties": {"forecast": "http://f", "forecastHourly": "http://h"}}
        with mock.patch.object(forecast, "_fetch_json", return_value=data):
            self.assertEqual(forecast._grid_urls(1.0, 2.0), ("http://f", "http://h"))

    def test_missing_urls_raises_api_error(self):
        with mock.patch.object(forecast, "_fetch_json", return_value={"properties": {}}):
            with self.assertRaises(ApiError) as ctx:
                forecast._grid_urls(1.0, 2.0)
        self.assertEqual(ctx.exception.status, 502)


class GetHourlyForecastTests(unittest.TestCase):
    def test_maps_periods_and_truncates_to_hours(self):
        periods = [
            {
                "startTime": f"2024-01-01T{h:02d}:00:00+00:00",
                "temperature": 50 + h,
                "temperatureUnit": "F",
                "shortForecast": "Sunny",
                "isDaytime": True,
                "probabilityOfPrecipitation": {"value": 10},
            }
            for h in range(30)
        ]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_hourly_forecast(1.0, 2.0, hours=24)
        self.assertEqual(len(result), 24)
        self.assertEqual(result[0]["icon_key"], "sun")
        self.assertEqual(result[0]["pop"], 10)


class GetDailyForecastTests(unittest.TestCase):
    def test_pairs_day_and_night_periods_by_date(self):
        periods = [
            {"startTime": "2024-01-01T06:00:00+00:00", "temperature": 70, "temperatureUnit": "F",
             "shortForecast": "Sunny", "isDaytime": True},
            {"startTime": "2024-01-01T18:00:00+00:00", "temperature": 50, "temperatureUnit": "F",
             "shortForecast": "Clear", "isDaytime": False},
        ]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_daily_forecast(1.0, 2.0, days=7)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["high"], 70)
        self.assertEqual(result[0]["low"], 50)

    def test_night_only_first_period_still_sets_icon(self):
        periods = [
            {"startTime": "2024-01-01T23:00:00+00:00", "temperature": 40, "temperatureUnit": "F",
             "shortForecast": "Clear", "isDaytime": False},
        ]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_daily_forecast(1.0, 2.0, days=7)
        self.assertEqual(result[0]["icon_key"], "moon")
        self.assertIsNone(result[0]["high"])

    def test_truncates_to_days(self):
        periods = [
            {"startTime": f"2024-01-{d:02d}T06:00:00+00:00", "temperature": 70, "temperatureUnit": "F",
             "shortForecast": "Sunny", "isDaytime": True}
            for d in range(1, 15)
        ]
        with mock.patch.object(forecast, "_grid_urls", return_value=("f", "h")), \
             mock.patch.object(forecast, "_fetch_json", return_value={"properties": {"periods": periods}}):
            result = forecast.get_daily_forecast(1.0, 2.0, days=7)
        self.assertEqual(len(result), 7)


class FetchJsonTests(unittest.TestCase):
    def test_http_error_raises_api_error(self):
        import urllib.error

        exc = urllib.error.HTTPError("http://x", 500, "err", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=exc):
            with self.assertRaises(ApiError) as ctx:
                forecast._fetch_json("http://x")
        self.assertEqual(ctx.exception.status, 500)

    def test_sends_user_agent(self):
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["ua"] = request.get_header("User-agent")
            return testutil.fake_urlopen(200, b"{}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            forecast._fetch_json("http://x")
        self.assertEqual(captured["ua"], forecast.USER_AGENT)


if __name__ == "__main__":
    unittest.main()
