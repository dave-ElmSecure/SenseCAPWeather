"""Tests for apache/cgi-bin/_records.py: day summaries, the store, backfill and the records themselves."""
import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import _records as records

#: 2024-01-01 00:00 UTC, epoch ms.
DAY_MS = 1704067200000


def payload(series):
    """A list_telemetry_data payload from {measurement_id: [(epoch_ms, value)]}."""
    ids = list(series)
    iso = lambda ms: datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).isoformat()  # noqa: E731
    return {"code": "0", "data": {"list": [[[1, i] for i in ids],
                                           [[[v, iso(t)] for t, v in series[i]] for i in ids]]}}


class SummaryTests(unittest.TestCase):
    """series_by_measurement() and summarize_day()."""

    def test_summary(self):
        """High/low, top gust, and rain that ignores a reset."""
        p = payload({
            "4097": [(DAY_MS + 1000, 3.0), (DAY_MS + 2000, -1.5), (DAY_MS - 1000, -20.0)],
            "4191": [(DAY_MS + 1000, 9.0), (DAY_MS + 3000, 12.5)],
            "4213": [(DAY_MS + 1000, 10.0), (DAY_MS + 2000, 11.0), (DAY_MS + 3000, 0.0), (DAY_MS + 4000, 0.5)],
        })
        summary = records.summarize_day(records.series_by_measurement(p), DAY_MS, DAY_MS + 86400000)
        self.assertEqual(summary, {"tmax": 3.0, "tmin": -1.5, "gust": 12.5, "rain": 1.5})

    def test_empty_and_malformed(self):
        """Nothing usable gives empty results rather than errors."""
        self.assertEqual(records.series_by_measurement({"data": {"list": "x"}}), {})
        self.assertEqual(records.summarize_day({}, 0, 1), {})


class StoreTests(unittest.TestCase):
    """The on-disk store, backfill and get_records()."""

    def setUp(self):
        """Point DATA_DIR at a fresh temporary directory."""
        self._tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(records, "DATA_DIR", self._tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def test_path_is_sanitized(self):
        """A device EUI can't escape DATA_DIR."""
        self.assertEqual(os.path.dirname(records.store_path("../../etc")), self._tmp.name)

    def test_round_trip(self):
        """Saved days load back; a missing or corrupt file loads as empty."""
        self.assertEqual(records.load_days("A1"), {})
        records.save_days("A1", {"2024-01-01": {"tmax": 1.0}})
        self.assertEqual(records.load_days("A1"), {"2024-01-01": {"tmax": 1.0}})
        with open(records.store_path("A1"), "w") as handle:
            handle.write("{not json")
        self.assertEqual(records.load_days("A1"), {})

    def test_missing_days_newest_first(self):
        """Yesterday first, skipping stored days, never today."""
        today = datetime.date(2024, 1, 10)
        missing = records.missing_days({"2024-01-09": {}}, today, history_days=3)
        self.assertEqual(missing, [datetime.date(2024, 1, 8), datetime.date(2024, 1, 7)])

    def test_backfill_fetches_a_limited_number_of_days(self):
        """Each view fetches at most BACKFILL_DAYS_PER_VIEW days, one request each, and stops on failure."""
        day = payload({"4097": [(DAY_MS + 1000, 5.0)]})
        body = json.dumps(day).encode()
        with mock.patch.object(common, "fetch_sensecap", return_value=(200, body)) as fetch:
            days = {}
            self.assertTrue(records.backfill(testutil.FAKE_CONFIG, "A1", "UTC", days, datetime.date(2024, 1, 2)))
        self.assertEqual(fetch.call_count, records.BACKFILL_DAYS_PER_VIEW)
        self.assertEqual(days["2024-01-01"], {"tmax": 5.0, "tmin": 5.0})
        self.assertEqual(days["2023-12-31"], {})
        with mock.patch.object(common, "fetch_sensecap", side_effect=common.ApiError(502, "down")):
            self.assertFalse(records.backfill(testutil.FAKE_CONFIG, "A1", "UTC", {}, datetime.date(2024, 1, 2)))

    def test_records_and_degree_days(self):
        """Records pick the extreme day, today included; degree days sum this month only."""
        days = {
            "2023-12-31": {"tmax": 30.0, "tmin": 20.0, "gust": 20.0, "rain": 9.0},
            "2024-01-01": {"tmax": 10.0, "tmin": -5.0, "gust": 5.0, "rain": 0.0},
            "2024-01-02": {},
        }
        result = records.compute_records(days)
        self.assertEqual(result["high"], (30.0, "2023-12-31"))
        self.assertEqual(result["low"], (-5.0, "2024-01-01"))
        self.assertEqual(result["wettest"], (9.0, "2023-12-31"))
        self.assertEqual((result["since"], result["day_count"]), ("2023-12-31", 2))
        heating, cooling = records.month_degree_days(days, datetime.date(2024, 1, 2))
        self.assertAlmostEqual(heating, 18.333 - 2.5, places=2)
        self.assertEqual(cooling, 0)

    def test_get_records_merges_today_and_saves(self):
        """get_records() backfills, saves, and lets today's summary set a record."""
        body = json.dumps(payload({})).encode()
        now_s = (DAY_MS + 12 * 3600000) / 1000
        with mock.patch.object(common, "fetch_sensecap", return_value=(200, body)):
            result = records.get_records(testutil.FAKE_CONFIG, "A1", "UTC", {"tmax": 41.0, "tmin": 30.0}, now_s)
        self.assertEqual(result["high"], (41.0, "2024-01-01"))
        self.assertIn("2023-12-31", records.load_days("A1"))
        self.assertNotIn("2024-01-01", records.load_days("A1"))


if __name__ == "__main__":
    unittest.main()
