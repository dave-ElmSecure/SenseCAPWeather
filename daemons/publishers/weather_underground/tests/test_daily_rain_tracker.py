"""Tests for daemons/publishers/weather_underground/src/daily_rain_tracker.py.

Covers DailyRainTracker's first-run behavior, normal same-day
accumulation, local-day rollover resetting the running total, a mid-day
station-counter reset (raw value drops without a day rollover), the
never-negative guarantee, and that state persists across separate
DailyRainTracker instances pointed at the same state file (simulating a
daemon restart).
"""
import datetime
import os
import tempfile
import unittest

import testutil  # noqa: F401

import daily_rain_tracker as drt

#: A fixed local-midday timestamp (epoch ms) used by most tests below, so
#: every reading in a test falls on the same local calendar day unless a
#: test deliberately picks a different one. Built from a local (not UTC)
#: datetime so this test behaves the same regardless of the host's own
#: timezone.
_NOON_LOCAL = datetime.datetime(2026, 8, 26, 12, 0, 0).astimezone()
_DAY1_MS = int(_NOON_LOCAL.timestamp() * 1000)
#: Same time of day, one local calendar day later.
_DAY2_MS = int((_NOON_LOCAL + datetime.timedelta(days=1)).timestamp() * 1000)


class DailyRainTrackerTests(unittest.TestCase):
    """Unit tests for daily_rain_tracker.DailyRainTracker."""

    def setUp(self):
        """Point every tracker created in a test at a fresh temp-file path."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._state_path = os.path.join(self._tmpdir.name, "dailyrain.json")

    def _tracker(self):
        """Builds a DailyRainTracker pointed at this test's state file."""
        return drt.DailyRainTracker(self._state_path)

    def test_first_reading_ever_returns_zero(self):
        """With no prior state, the very first update() must return 0.0 rather than the raw counter value."""
        tracker = self._tracker()
        self.assertEqual(tracker.update(143.2, _DAY1_MS), 0.0)

    def test_same_day_accumulation_sums_deltas(self):
        """Successive same-day readings must sum only the (non-negative) increments between them."""
        tracker = self._tracker()
        tracker.update(100.0, _DAY1_MS)
        self.assertAlmostEqual(tracker.update(102.5, _DAY1_MS + 1000), 2.5)
        self.assertAlmostEqual(tracker.update(105.0, _DAY1_MS + 2000), 5.0)

    def test_unchanged_counter_adds_nothing(self):
        """A reading with the same raw value as the last one must not change the running total."""
        tracker = self._tracker()
        tracker.update(50.0, _DAY1_MS)
        self.assertEqual(tracker.update(50.0, _DAY1_MS + 1000), 0.0)

    def test_local_day_rollover_resets_running_total(self):
        """A reading on a new local calendar day must not carry yesterday's total forward."""
        tracker = self._tracker()
        tracker.update(100.0, _DAY1_MS)
        tracker.update(130.0, _DAY1_MS + 1000)  # 30mm fell "yesterday"
        # New local day: the counter keeps climbing (it never resets on
        # its own), but today's total must start back at 0 and only count
        # today's own increment.
        self.assertAlmostEqual(tracker.update(135.0, _DAY2_MS), 5.0)

    def test_mid_day_counter_reset_is_not_lost(self):
        """A raw value that drops without a day rollover (station reset) must be counted as new rain, not a negative delta."""
        tracker = self._tracker()
        tracker.update(100.0, _DAY1_MS)
        tracker.update(120.0, _DAY1_MS + 1000)  # 20mm so far today
        # Station rebooted and its counter restarted from a small value.
        total = tracker.update(3.0, _DAY1_MS + 2000)
        self.assertAlmostEqual(total, 23.0)  # 20mm carried + 3mm post-reset

    def test_result_is_never_negative(self):
        """update() must never return a negative total, however the raw counter behaves."""
        tracker = self._tracker()
        tracker.update(0.0, _DAY1_MS)
        total = tracker.update(0.0, _DAY1_MS + 1000)
        self.assertGreaterEqual(total, 0.0)

    def test_state_persists_across_instances(self):
        """A fresh DailyRainTracker pointed at the same state file must resume the prior running total (simulating a daemon restart)."""
        first = self._tracker()
        first.update(100.0, _DAY1_MS)
        first.update(107.0, _DAY1_MS + 1000)

        second = self._tracker()
        self.assertAlmostEqual(second.update(110.0, _DAY1_MS + 2000), 10.0)

    def test_corrupt_state_file_is_treated_as_no_prior_state(self):
        """A state file containing invalid JSON must be recovered from as if no state existed, not raise."""
        with open(self._state_path, "w", encoding="utf-8") as handle:
            handle.write("not json")
        tracker = self._tracker()
        self.assertEqual(tracker.update(50.0, _DAY1_MS), 0.0)


if __name__ == "__main__":
    unittest.main()
