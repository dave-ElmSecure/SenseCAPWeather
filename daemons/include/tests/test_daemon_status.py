import tempfile
import unittest

import testutil  # noqa: F401

import daemon_status


class StatusTrackerTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)

    def _tracker(self):
        return daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)

    def test_fresh_tracker_has_default_state(self):
        tracker = self._tracker()
        self.assertIsNone(tracker.state["last_started"])
        self.assertEqual(tracker.state["requests_total"], 0)

    def test_record_start_sets_last_started_and_persists(self):
        tracker = self._tracker()
        tracker.record_start()
        self.assertIsNotNone(tracker.state["last_started"])
        loaded = daemon_status.load_status(tracker.status_path)
        self.assertEqual(loaded["last_started"], tracker.state["last_started"])

    def test_record_request_result_success_updates_counters(self):
        tracker = self._tracker()
        tracker.record_request_result(True)
        self.assertEqual(tracker.state["requests_total"], 1)
        self.assertEqual(tracker.state["requests_succeeded"], 1)
        self.assertEqual(tracker.state["requests_failed"], 0)
        self.assertIsNotNone(tracker.state["last_success_time"])

    def test_record_request_result_failure_updates_counters_and_error(self):
        tracker = self._tracker()
        tracker.record_request_result(False, error_detail="HTTP 500")
        self.assertEqual(tracker.state["requests_total"], 1)
        self.assertEqual(tracker.state["requests_failed"], 1)
        self.assertEqual(tracker.state["last_error_detail"], "HTTP 500")
        self.assertIsNotNone(tracker.state["last_failure_time"])
        self.assertIsNotNone(tracker.state["last_error_time"])

    def test_record_error_updates_error_fields_without_touching_counters(self):
        tracker = self._tracker()
        tracker.record_error("config broke")
        self.assertEqual(tracker.state["last_error_detail"], "config broke")
        self.assertEqual(tracker.state["requests_total"], 0)

    def test_restart_recovers_prior_state_from_disk(self):
        tracker = self._tracker()
        tracker.record_request_result(True)
        second = self._tracker()
        self.assertEqual(second.state["requests_total"], 1)

    def test_status_file_is_world_readable(self):
        import os
        import stat

        tracker = self._tracker()
        tracker.record_start()
        mode = stat.S_IMODE(os.stat(tracker.status_path).st_mode)
        self.assertEqual(mode & 0o644, 0o644)


class LoadStatusTests(unittest.TestCase):
    def test_missing_file_returns_none(self):
        self.assertIsNone(daemon_status.load_status("/nonexistent/path.json"))

    def test_corrupt_file_returns_none(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            f.write("not json{{{")
            path = f.name
        self.assertIsNone(daemon_status.load_status(path))


class FormatReportTests(unittest.TestCase):
    def test_none_state_reports_never_run(self):
        report = daemon_status.format_report("testd", None)
        self.assertIn("no status recorded yet", report)

    def test_state_with_no_events_shows_never(self):
        state = daemon_status.StatusTracker._default_state()
        report = daemon_status.format_report("testd", state)
        self.assertIn("Last started:          never", report)
        self.assertIn("Detail:              (none)", report)

    def test_state_with_events_shows_counts_and_elapsed_time(self):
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


if __name__ == "__main__":
    unittest.main()
