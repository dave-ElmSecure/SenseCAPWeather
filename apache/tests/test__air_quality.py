"""Tests for apache/cgi-bin/_air_quality.py.

Covers aqi_tier()'s EPA tier boundaries, get_air_quality()'s cache
hit/miss/error paths, get_air_quality_history()'s range validation and
window/null filtering, get_air_quality_forecast()'s hourly/daily bucketing
(including timezone fallback and null skipping), nearest_hourly_aqi()'s
tolerance-based lookup, and _fetch_raw()'s HTTP error/timeout handling.
"""
import json
import unittest
from unittest import mock

import testutil  # noqa: F401

import _air_quality as air_quality
from _common import ApiError


class AqiTierTests(unittest.TestCase):
    """Unit tests for _air_quality.aqi_tier()."""

    def test_good(self):
        """AQI 0-50 must classify as ("good", "Good")."""
        self.assertEqual(air_quality.aqi_tier(0), ("good", "Good"))
        self.assertEqual(air_quality.aqi_tier(50), ("good", "Good"))

    def test_moderate(self):
        """AQI 51-100 must classify as ("warning", "Moderate")."""
        self.assertEqual(air_quality.aqi_tier(51), ("warning", "Moderate"))
        self.assertEqual(air_quality.aqi_tier(100), ("warning", "Moderate"))

    def test_unhealthy_for_sensitive_groups(self):
        """AQI 101-150 must classify as ("serious", "Unhealthy for Sensitive Groups")."""
        self.assertEqual(air_quality.aqi_tier(101), ("serious", "Unhealthy for Sensitive Groups"))

    def test_unhealthy(self):
        """AQI 151-200 must classify as ("critical", "Unhealthy")."""
        self.assertEqual(air_quality.aqi_tier(151), ("critical", "Unhealthy"))

    def test_very_unhealthy(self):
        """AQI 201-300 must classify as ("critical", "Very Unhealthy")."""
        self.assertEqual(air_quality.aqi_tier(201), ("critical", "Very Unhealthy"))

    def test_hazardous_beyond_all_tiers(self):
        """AQI above 300 must classify as ("critical", "Hazardous")."""
        self.assertEqual(air_quality.aqi_tier(301), ("critical", "Hazardous"))
        self.assertEqual(air_quality.aqi_tier(500), ("critical", "Hazardous"))


class GetAirQualityTests(unittest.TestCase):
    """Unit tests for _air_quality.get_air_quality()."""

    def test_cache_hit_skips_network(self):
        """A fresh cache entry must be used directly, without calling `_fetch_raw`."""
        body = json.dumps({"current": {"us_aqi": 42, "pm2_5": 5, "pm10": 10, "time": "2024-01-01T00:00"}}).encode()
        with mock.patch.object(air_quality.cache, "read", return_value=(200, body)), \
             mock.patch.object(air_quality, "_fetch_raw") as fetch_raw:
            result = air_quality.get_air_quality(1.0, 2.0)
        fetch_raw.assert_not_called()
        self.assertEqual(result["aqi"], 42)
        self.assertEqual(result["pm2_5"], 5)

    def test_cache_miss_fetches_and_writes(self):
        """A cache miss must trigger a live fetch and write the result back to the cache."""
        body = json.dumps({"current": {"us_aqi": 42, "time": "2024-01-01T00:00"}}).encode()
        with mock.patch.object(air_quality.cache, "read", return_value=None), \
             mock.patch.object(air_quality, "_fetch_raw", return_value=(200, body)), \
             mock.patch.object(air_quality.cache, "write") as cache_write:
            air_quality.get_air_quality(1.0, 2.0)
        cache_write.assert_called_once()

    def test_missing_aqi_raises_api_error(self):
        """A response with no `us_aqi` value must raise ApiError with status 502."""
        body = json.dumps({"current": {}}).encode()
        with mock.patch.object(air_quality.cache, "read", return_value=(200, body)):
            with self.assertRaises(ApiError) as ctx:
                air_quality.get_air_quality(1.0, 2.0)
        self.assertEqual(ctx.exception.status, 502)


class GetAirQualityHistoryTests(unittest.TestCase):
    """Unit tests for _air_quality.get_air_quality_history()."""

    def test_invalid_range_raises_400(self):
        """A `range_key` outside {24h, 7d, 30d} must raise ApiError with status 400."""
        with self.assertRaises(ApiError) as ctx:
            air_quality.get_air_quality_history(1.0, 2.0, "bogus")
        self.assertEqual(ctx.exception.status, 400)

    def test_filters_to_window_and_skips_nulls(self):
        """Points outside the requested window and null AQI values must both be excluded from the result."""
        import datetime

        now = datetime.datetime.now(datetime.timezone.utc)
        in_window = (now - datetime.timedelta(hours=1)).replace(microsecond=0).isoformat().replace("+00:00", "")
        out_of_window = (now - datetime.timedelta(days=10)).replace(microsecond=0).isoformat().replace("+00:00", "")
        payload = {
            "hourly": {
                "time": [out_of_window, in_window, "2024-01-01T00:00"],
                "us_aqi": [10, 20, None],
            }
        }
        with mock.patch.object(air_quality, "_fetch", return_value=payload):
            result = air_quality.get_air_quality_history(1.0, 2.0, "24h")
        self.assertEqual(result["label"], "Air Quality")
        self.assertEqual(len(result["points"]), 1)
        self.assertEqual(result["points"][0][1], 20)


class GetAirQualityForecastTests(unittest.TestCase):
    """Unit tests for _air_quality.get_air_quality_forecast()."""

    def test_buckets_hourly_and_daily(self):
        """Hourly points must appear individually in `hourly`, and be reduced to a per-date maximum in `daily`."""
        payload = {
            "hourly": {
                "time": ["2024-01-01T05:00", "2024-01-01T10:00"],
                "us_aqi": [30, 60],
            }
        }
        with mock.patch.object(air_quality, "_fetch", return_value=payload):
            result = air_quality.get_air_quality_forecast(1.0, 2.0, "UTC")
        self.assertEqual(len(result["hourly"]), 2)
        self.assertEqual(result["daily"]["2024-01-01"], 60)

    def test_bad_timezone_falls_back_to_utc(self):
        """An invalid/unknown `tz_name` must fall back to UTC for date bucketing rather than raising."""
        payload = {"hourly": {"time": ["2024-01-01T05:00"], "us_aqi": [30]}}
        with mock.patch.object(air_quality, "_fetch", return_value=payload):
            result = air_quality.get_air_quality_forecast(1.0, 2.0, "Not/AZone")
        self.assertEqual(result["daily"]["2024-01-01"], 30)

    def test_null_values_are_skipped(self):
        """A null AQI value must be excluded from both the `hourly` and `daily` results."""
        payload = {"hourly": {"time": ["2024-01-01T05:00"], "us_aqi": [None]}}
        with mock.patch.object(air_quality, "_fetch", return_value=payload):
            result = air_quality.get_air_quality_forecast(1.0, 2.0)
        self.assertEqual(result["hourly"], {})
        self.assertEqual(result["daily"], {})


class NearestHourlyAqiTests(unittest.TestCase):
    """Unit tests for _air_quality.nearest_hourly_aqi()."""

    def test_exact_match(self):
        """A timestamp present exactly in `hourly_by_epoch` must return that entry's value directly."""
        self.assertEqual(air_quality.nearest_hourly_aqi({1000: 5}, 1000), 5)

    def test_within_tolerance_returns_nearest(self):
        """A timestamp within `tolerance_ms` of an available hour must return that hour's value."""
        hourly = {1000: 5, 10_000_000: 9}
        self.assertEqual(air_quality.nearest_hourly_aqi(hourly, 1000 + 60_000, tolerance_ms=30 * 60 * 1000), 5)

    def test_outside_tolerance_returns_none(self):
        """A timestamp farther than `tolerance_ms` from any available hour must return None."""
        hourly = {1000: 5}
        self.assertIsNone(air_quality.nearest_hourly_aqi(hourly, 1000 + 60 * 60 * 1000, tolerance_ms=100))

    def test_empty_hourly_returns_none(self):
        """An empty `hourly_by_epoch` dict must return None regardless of the target timestamp."""
        self.assertIsNone(air_quality.nearest_hourly_aqi({}, 1000))


class FetchRawTests(unittest.TestCase):
    """Unit tests for _air_quality._fetch_raw()."""

    def test_http_error_raises_api_error_with_upstream_status(self):
        """An HTTPError from Open-Meteo must raise ApiError carrying that same upstream status code."""
        import urllib.error

        exc = urllib.error.HTTPError("http://x", 503, "unavailable", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=exc):
            with self.assertRaises(ApiError) as ctx:
                air_quality._fetch_raw({"latitude": 1})
        self.assertEqual(ctx.exception.status, 503)

    def test_timeout_raises_504(self):
        """A request timeout must raise ApiError with status 504."""
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(ApiError) as ctx:
                air_quality._fetch_raw({"latitude": 1})
        self.assertEqual(ctx.exception.status, 504)


if __name__ == "__main__":
    unittest.main()
