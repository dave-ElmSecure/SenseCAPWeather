"""Tests for daemons/publishers/cwop/src/rain_tracker.py.

Covers RainAccumulationTracker's first-run behavior, normal same-day
accumulation, local-day rollover resetting the since-midnight total, a
mid-day station-counter reset, the never-negative guarantee for both
totals, the trailing-24-hour window actually sliding (old increments
drop out, the since-midnight reset doesn't affect it), and that state
(including the log backing the 24-hour window) persists across separate
RainAccumulationTracker instances pointed at the same state file
(simulating a daemon restart), and that re-folding an already-seen
reading timestamp (what a failed publish's retry does) is a no-op both
within one process and across a restart.
"""
import datetime
import json
import os
import tempfile
import unittest

import testutil  # noqa: F401

import rain_tracker as rt

#: A fixed local-midday timestamp (epoch ms) used by most tests below, so
#: every reading in a test falls on the same local calendar day unless a
#: test deliberately picks a different one. Built from a local (not UTC)
#: datetime so this test behaves the same regardless of the host's own
#: timezone.
_NOON_LOCAL = datetime.datetime(2026, 8, 26, 12, 0, 0).astimezone()
_DAY1_MS = int(_NOON_LOCAL.timestamp() * 1000)
#: Same time of day, one local calendar day later.
_DAY2_MS = int((_NOON_LOCAL + datetime.timedelta(days=1)).timestamp() * 1000)
#: One hour, in milliseconds — used to space out readings within a day.
_ONE_HOUR_MS = 60 * 60 * 1000


class RainAccumulationTrackerTests(unittest.TestCase):
    """Unit tests for rain_tracker.RainAccumulationTracker."""

    def setUp(self):
        """Point every tracker created in a test at a fresh temp-file path."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._state_path = os.path.join(self._tmpdir.name, "rain.json")

    def _tracker(self):
        """Builds a RainAccumulationTracker pointed at this test's state file."""
        return rt.RainAccumulationTracker(self._state_path)

    def test_first_reading_ever_returns_zero_for_both(self):
        """With no prior state, the very first update() must return (0.0, 0.0) rather than the raw counter value."""
        tracker = self._tracker()
        self.assertEqual(tracker.update(143.2, _DAY1_MS), (0.0, 0.0))

    def test_repeated_reading_timestamp_is_idempotent(self):
        """Re-folding the same reading (what a failed publish's retry does) must return identical totals and not grow the increment log."""
        tracker = self._tracker()
        tracker.update(100.0, _DAY1_MS)
        first = tracker.update(102.5, _DAY1_MS + 1000)

        for _ in range(3):
            self.assertEqual(tracker.update(102.5, _DAY1_MS + 1000), first)

        with open(self._state_path, encoding="utf-8") as handle:
            state = json.load(handle)
        # One entry for the seeding reading's own zero delta, one for the
        # 2.5mm increment — the three replays above must add nothing.
        self.assertEqual(len(state["recent_deltas_mm"]), 1)

    def test_repeated_reading_is_idempotent_across_restarts(self):
        """A replay after a daemon restart must be recognized too, since the last-folded timestamp is persisted alongside the totals."""
        first_tracker = self._tracker()
        first_tracker.update(100.0, _DAY1_MS)
        expected = first_tracker.update(102.5, _DAY1_MS + 1000)

        reloaded = self._tracker()
        self.assertEqual(reloaded.update(102.5, _DAY1_MS + 1000), expected)

    def test_same_day_accumulation_sums_deltas_for_both_totals(self):
        """Successive same-day readings must sum only the (non-negative) increments between them, for both totals."""
        tracker = self._tracker()
        tracker.update(100.0, _DAY1_MS)
        since_midnight, last_24h = tracker.update(102.5, _DAY1_MS + 1000)
        self.assertAlmostEqual(since_midnight, 2.5)
        self.assertAlmostEqual(last_24h, 2.5)
        since_midnight, last_24h = tracker.update(105.0, _DAY1_MS + 2000)
        self.assertAlmostEqual(since_midnight, 5.0)
        self.assertAlmostEqual(last_24h, 5.0)

    def test_local_day_rollover_resets_since_midnight_but_not_last_24h(self):
        """A new local calendar day must reset the since-midnight total but leave the trailing-24-hour total tracking the actual sliding window."""
        tracker = self._tracker()
        tracker.update(100.0, _DAY1_MS)
        tracker.update(130.0, _DAY1_MS + _ONE_HOUR_MS)  # 30mm "yesterday", 1h before day2 noon
        since_midnight, last_24h = tracker.update(135.0, _DAY2_MS)
        # New local day: since-midnight starts back at 0 and only counts
        # today's own increment (5mm)...
        self.assertAlmostEqual(since_midnight, 5.0)
        # ...but the trailing 24 hours still includes both the 30mm from
        # just under a day ago and the new 5mm, since neither has aged out
        # of the sliding window yet.
        self.assertAlmostEqual(last_24h, 35.0)

    def test_last_24h_window_drops_increments_older_than_24_hours(self):
        """An increment older than 24 hours relative to the current reading must no longer count toward the trailing-24-hour total."""
        tracker = self._tracker()
        tracker.update(100.0, _DAY1_MS)
        tracker.update(110.0, _DAY1_MS + _ONE_HOUR_MS)  # 10mm, 1h into day1
        # 25 hours later: the 10mm increment above is now outside the
        # trailing 24-hour window.
        since_midnight, last_24h = tracker.update(112.0, _DAY1_MS + 25 * _ONE_HOUR_MS)
        self.assertAlmostEqual(last_24h, 2.0)  # only this reading's own 2mm increment
        self.assertGreaterEqual(since_midnight, 0.0)

    def test_mid_day_counter_reset_is_not_lost(self):
        """A raw value that drops without a day rollover (station reset) must be counted as new rain in both totals, not a negative delta."""
        tracker = self._tracker()
        tracker.update(100.0, _DAY1_MS)
        tracker.update(120.0, _DAY1_MS + 1000)  # 20mm so far today
        # Station rebooted and its counter restarted from a small value.
        since_midnight, last_24h = tracker.update(3.0, _DAY1_MS + 2000)
        self.assertAlmostEqual(since_midnight, 23.0)  # 20mm carried + 3mm post-reset
        self.assertAlmostEqual(last_24h, 23.0)

    def test_both_totals_are_never_negative(self):
        """update() must never return a negative total for either figure, however the raw counter behaves."""
        tracker = self._tracker()
        tracker.update(0.0, _DAY1_MS)
        since_midnight, last_24h = tracker.update(0.0, _DAY1_MS + 1000)
        self.assertGreaterEqual(since_midnight, 0.0)
        self.assertGreaterEqual(last_24h, 0.0)

    def test_state_persists_across_instances(self):
        """A fresh RainAccumulationTracker pointed at the same state file must resume both prior running totals (simulating a daemon restart)."""
        first = self._tracker()
        first.update(100.0, _DAY1_MS)
        first.update(107.0, _DAY1_MS + 1000)

        second = self._tracker()
        since_midnight, last_24h = second.update(110.0, _DAY1_MS + 2000)
        self.assertAlmostEqual(since_midnight, 10.0)
        self.assertAlmostEqual(last_24h, 10.0)

    def test_last_24h_log_persists_across_instances(self):
        """The log of recent increments backing the trailing-24-hour window must also survive a restart, not just the totals."""
        first = self._tracker()
        first.update(100.0, _DAY1_MS)
        first.update(130.0, _DAY1_MS + _ONE_HOUR_MS)  # 30mm, still within 24h of day2 noon

        second = rt.RainAccumulationTracker(self._state_path)
        _, last_24h = second.update(135.0, _DAY2_MS)  # +5mm, ~23h after the 30mm increment
        self.assertAlmostEqual(last_24h, 35.0)

    def test_corrupt_state_file_is_treated_as_no_prior_state(self):
        """A state file containing invalid JSON must be recovered from as if no state existed, not raise."""
        with open(self._state_path, "w", encoding="utf-8") as handle:
            handle.write("not json")
        tracker = self._tracker()
        self.assertEqual(tracker.update(50.0, _DAY1_MS), (0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
