"""Tests for daemons/include/src/daemon_status.py.

Covers StatusTracker's default state, record_start()/
record_request_result()/record_error()'s state updates and persistence
(including recovery across a restart and world-readable file
permissions), load_status()'s missing/corrupt-file handling, and
format_report()'s rendering for both an empty and a populated state.
"""
import datetime
import tempfile
import unittest

import testutil  # noqa: F401

import daemon_status


class StatusTrackerTests(unittest.TestCase):
    """Unit tests for daemon_status.StatusTracker."""

    def setUp(self):
        """Create a fresh temporary directory to back each test's status file."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)

    def _tracker(self):
        """Return a new StatusTracker rooted at this test's temporary directory."""
        return daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)

    def test_fresh_tracker_has_default_state(self):
        """A tracker with no pre-existing status file must start with every field at its documented default."""
        tracker = self._tracker()
        self.assertIsNone(tracker.state["last_started"])
        self.assertEqual(tracker.state["requests_total"], 0)

    def test_record_start_sets_last_started_and_persists(self):
        """record_start() must set last_started and persist it so a fresh load_status() sees the same value."""
        tracker = self._tracker()
        tracker.record_start()
        self.assertIsNotNone(tracker.state["last_started"])
        loaded = daemon_status.load_status(tracker.status_path)
        self.assertEqual(loaded["last_started"], tracker.state["last_started"])

    def test_record_request_result_success_updates_counters(self):
        """A successful request must increment requests_total/requests_succeeded and set last_success_time, leaving requests_failed at 0."""
        tracker = self._tracker()
        tracker.record_request_result(True)
        self.assertEqual(tracker.state["requests_total"], 1)
        self.assertEqual(tracker.state["requests_succeeded"], 1)
        self.assertEqual(tracker.state["requests_failed"], 0)
        self.assertIsNotNone(tracker.state["last_success_time"])

    def test_record_request_result_failure_updates_counters_and_error(self):
        """A failed request must increment requests_total/requests_failed and set last_failure_time/last_error_time/last_error_detail."""
        tracker = self._tracker()
        tracker.record_request_result(False, error_detail="HTTP 500")
        self.assertEqual(tracker.state["requests_total"], 1)
        self.assertEqual(tracker.state["requests_failed"], 1)
        self.assertEqual(tracker.state["last_error_detail"], "HTTP 500")
        self.assertIsNotNone(tracker.state["last_failure_time"])
        self.assertIsNotNone(tracker.state["last_error_time"])

    def test_record_error_updates_error_fields_without_touching_counters(self):
        """record_error() must update the error fields but must not affect the HTTP request counters."""
        tracker = self._tracker()
        tracker.record_error("config broke")
        self.assertEqual(tracker.state["last_error_detail"], "config broke")
        self.assertEqual(tracker.state["requests_total"], 0)

    def test_restart_recovers_prior_state_from_disk(self):
        """A newly-constructed tracker pointed at the same status_dir must recover the previously-persisted state."""
        tracker = self._tracker()
        tracker.record_request_result(True)
        second = self._tracker()
        self.assertEqual(second.state["requests_total"], 1)

    def test_status_file_is_world_readable(self):
        """The persisted status file must be readable by any user (0o644), since a status script may run as a different user."""
        import os
        import stat

        tracker = self._tracker()
        tracker.record_start()
        mode = stat.S_IMODE(os.stat(tracker.status_path).st_mode)
        self.assertEqual(mode & 0o644, 0o644)


class LoadStatusTests(unittest.TestCase):
    """Unit tests for daemon_status.load_status()."""

    def test_missing_file_returns_none(self):
        """A path with no file at all must return None."""
        self.assertIsNone(daemon_status.load_status("/nonexistent/path.json"))

    def test_corrupt_file_returns_none(self):
        """A file containing invalid JSON must return None rather than raising."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            f.write("not json{{{")
            path = f.name
        self.assertIsNone(daemon_status.load_status(path))


class FormatReportTests(unittest.TestCase):
    """Unit tests for daemon_status.format_report()."""

    def test_none_state_reports_never_run(self):
        """A None state (daemon has never run) must produce a "no status recorded yet" message."""
        report = daemon_status.format_report("testd", None)
        self.assertIn("no status recorded yet", report)

    def test_state_with_no_events_shows_never(self):
        """A freshly-defaulted state must render every unset timestamp/detail field as "never"/"(none)"."""
        state = daemon_status.StatusTracker._default_state()
        report = daemon_status.format_report("testd", state)
        self.assertIn("Last started:          never", report)
        self.assertIn("Detail:              (none)", report)

    def test_state_with_events_shows_counts_and_elapsed_time(self):
        """A populated state must render its request counts and an "ago"-suffixed elapsed time for its most recent success."""
        state = daemon_status.StatusTracker._default_state()
        state["requests_total"] = 5
        state["requests_succeeded"] = 4
        state["requests_failed"] = 1
        state["last_success_time"] = daemon_status._now_iso()
        report = daemon_status.format_report("testd", state)
        self.assertIn("HTTP requests handled: 5", report)
        self.assertIn("Succeeded:           4", report)
        self.assertIn("Failed:              1", report)
        self.assertIn("ago", report)


    def test_a_future_timestamp_renders_as_zero_rather_than_negative(self):
        """A clock that stepped backwards leaves a recorded time in the future; the elapsed figure must floor at zero rather than render as "-1d 23:59:55"."""
        future = (
            datetime.datetime.now().astimezone() + datetime.timedelta(minutes=5)
        ).isoformat(timespec="seconds")
        report = daemon_status.format_report("d", {"last_success_time": future})
        self.assertIn("Time since last success: 00:00:00 ago", report)
        self.assertNotIn("-1d", report)


class FormatReportPathsTests(unittest.TestCase):
    """Unit tests for format_report()'s optional paths block."""

    PATHS = {
        "Executable": "/opt/sensecap-weather/poller/src/poller.py",
        "Log file": "/var/log/sensecap-weather/sensecap-poller.log",
        "Config file": "/etc/sensecap-weather/poller.ini",
    }

    def test_paths_are_appended_to_a_normal_report(self):
        """All three paths must appear under a Paths heading, after the existing metrics."""
        report = daemon_status.format_report("testd", daemon_status.StatusTracker._default_state(), paths=self.PATHS)

        self.assertIn("  Paths:", report)
        for value in self.PATHS.values():
            self.assertIn(value, report)
        self.assertGreater(report.index("Paths:"), report.index("Time since last failure"))

    def test_paths_are_included_when_no_status_was_recorded(self):
        """The never-run branch returns early, so it needs its own paths handling — the block must appear there too."""
        report = daemon_status.format_report("testd", None, paths=self.PATHS)

        self.assertIn("no status recorded yet", report)
        self.assertIn(self.PATHS["Config file"], report)

    def test_omitting_paths_leaves_the_report_unchanged(self):
        """paths is optional: existing callers that pass nothing must get byte-identical output to before."""
        state = daemon_status.StatusTracker._default_state()

        self.assertNotIn("Paths:", daemon_status.format_report("testd", state))
        self.assertNotIn("Paths:", daemon_status.format_report("testd", None))

    def test_labels_are_aligned_to_a_common_width(self):
        """The paths must line up in a terminal, so every label is padded to the longest one."""
        report = daemon_status.format_report("testd", None, paths=self.PATHS)
        columns = [line.index("/") for line in report.splitlines() if line.startswith("    ") and "/" in line]

        self.assertEqual(len(columns), 3)
        self.assertEqual(len(set(columns)), 1)


if __name__ == "__main__":
    unittest.main()
