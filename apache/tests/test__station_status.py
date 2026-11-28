"""Unit tests for cgi-bin/_station_status.py."""

import json
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401  (puts cgi-bin on sys.path)

import _cache as cache
import _station_status as ss
from _common import ApiError

# The live response shape, captured from SenseCAP (device EUI anonymized).
LIVE_BODY = (
    b'{"code":"0","data":[{"device_eui":"X","latest_message_time":"2026-11-28T17:20:35.046Z",'
    b'"online_status":1,"battery_status":1,"battery_digit":100,"report_frequency":5}]}'
)
MINUTE = 60 * 1000


class ParseStationStatusTests(unittest.TestCase):
    """Unit tests for parse_station_status()."""

    def test_parses_live_shape(self):
        """The captured response parses to an online, healthy, 5-minute station."""
        self.assertEqual(
            ss.parse_station_status(json.loads(LIVE_BODY)),
            {"online": True, "battery_low": False, "battery_percent": 100, "report_interval_minutes": 5},
        )

    def test_offline_low_battery_and_unknown_frequency(self):
        """online_status 0, battery_status 0, and report_frequency -1 map to offline/low/None."""
        status = ss.parse_station_status(
            {"code": "0", "data": [{"online_status": 0, "battery_status": 0, "battery_digit": 9, "report_frequency": -1}]}
        )
        self.assertEqual(status, {"online": False, "battery_low": True, "battery_percent": 9, "report_interval_minutes": None})

    def test_errors_raise(self):
        """A SenseCAP error code or an empty device list raises ApiError."""
        with self.assertRaises(ApiError):
            ss.parse_station_status({"code": "11", "msg": "bad"})
        with self.assertRaises(ApiError):
            ss.parse_station_status({"code": "0", "data": []})


class StationWarningsTests(unittest.TestCase):
    """Unit tests for station_warnings() and warning_message()."""

    HEALTHY = {"online": True, "battery_low": False, "battery_percent": 100, "report_interval_minutes": 5}

    def test_no_warnings_when_healthy(self):
        """Fresh readings from a healthy station: nothing."""
        self.assertEqual(ss.station_warnings(100 * MINUTE, self.HEALTHY, 110 * MINUTE), [])

    def test_stale_without_status(self):
        """Readings older than 30 minutes warn even when the status is unknown."""
        self.assertEqual(ss.station_warnings(0, None, 31 * MINUTE), [{"kind": "stale", "since_ms": 0}])

    def test_threshold_follows_report_interval(self):
        """A 20-minute station gets an hour of grace."""
        slow = dict(self.HEALTHY, report_interval_minutes=20)
        self.assertEqual(ss.stale_threshold_ms(slow), 60 * MINUTE)
        self.assertEqual(ss.station_warnings(0, slow, 45 * MINUTE), [])

    def test_offline_only_when_not_stale_and_battery(self):
        """Offline shows only for fresh readings; battery-low shows either way."""
        bad = {"online": False, "battery_low": True, "battery_percent": 12, "report_interval_minutes": 5}
        self.assertEqual(ss.station_warnings(0, bad, 0),
                         [{"kind": "offline"}, {"kind": "battery_low", "percent": 12}])
        self.assertEqual(ss.station_warnings(0, bad, 60 * MINUTE),
                         [{"kind": "stale", "since_ms": 0}, {"kind": "battery_low", "percent": 12}])

    def test_messages(self):
        """Each kind has readable text, with a short "ago"."""
        self.assertEqual(ss.warning_message({"kind": "stale", "since_ms": 0}, 130 * MINUTE, "2:05 PM"),
                         "No new readings from the station since 2:05 PM (2 hr, 10 min ago).")
        self.assertEqual(ss.warning_message({"kind": "stale", "since_ms": 0}, (2 * 1440 + 60) * MINUTE, "Jan 1"),
                         "No new readings from the station since Jan 1 (2 days, 1 hr ago).")
        self.assertEqual(ss.warning_message({"kind": "offline"}, 0), "SenseCAP reports the station as offline.")
        self.assertEqual(ss.warning_message({"kind": "battery_low", "percent": None}, 0), "The station's battery is low.")


class FetchStationStatusTests(unittest.TestCase):
    """Unit tests for fetch_station_status()."""

    def setUp(self):
        """Redirect the on-disk cache to a fresh temporary directory."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        patcher = mock.patch.object(cache, "CACHE_DIR", self._tmpdir.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_posts_and_caches(self):
        """One POST to view_device_running_status; a second call is served from cache."""
        with mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, LIVE_BODY)) as urlopen:
            first = ss.fetch_station_status("EUI", dict(testutil.FAKE_CONFIG))
            second = ss.fetch_station_status("EUI", dict(testutil.FAKE_CONFIG))
        self.assertEqual(first, second)
        self.assertEqual(urlopen.call_count, 1)
        request = urlopen.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/view_device_running_status"))
        self.assertEqual(json.loads(request.data), {"device_euis": ["EUI"]})

    def test_http_error_raises(self):
        """A non-200 status raises ApiError."""
        with mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(500, b"{}")):
            with self.assertRaises(ApiError):
                ss.fetch_station_status("EUI", dict(testutil.FAKE_CONFIG))


if __name__ == "__main__":
    unittest.main()
