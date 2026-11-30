"""Tests for daemons/publishers/weathercloud/src/status_report.py.

Covers main()'s two outcomes: no status recorded yet (exit code 1, an
explanatory message) and an existing status file (exit code 0, the
rendered report — headed by this daemon's own DAEMON_NAME — printed to
stdout).
"""
import io
import ntpath
import os
import posixpath
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import status_report


class MainTests(unittest.TestCase):
    """Unit tests for status_report.main()."""

    def test_no_status_recorded_returns_1(self):
        """With no status file (daemon never run), main() must print the "never recorded" message and return exit code 1."""
        with mock.patch.object(daemon_status, "load_status", return_value=None), \
             mock.patch("sys.stdout", io.StringIO()) as out:
            exit_code = status_report.main()
        self.assertEqual(exit_code, 1)
        self.assertIn("no status recorded yet", out.getvalue())

    def test_existing_status_returns_0(self):
        """With an existing status file, main() must print a report headed by this daemon's own name and return exit code 0."""
        state = daemon_status.StatusTracker._default_state()
        with mock.patch.object(daemon_status, "load_status", return_value=state), \
             mock.patch("sys.stdout", io.StringIO()) as out:
            exit_code = status_report.main()
        self.assertEqual(exit_code, 0)
        self.assertIn("sensecap-weathercloud-publisher status:", out.getvalue())


class DaemonPathsTests(unittest.TestCase):
    """Unit tests for status_report.daemon_paths()."""

    def test_reports_executable_log_and_config_paths(self):
        """All three paths required of the status report must be present, absolute, and point at the expected filenames."""
        paths = status_report.daemon_paths()

        self.assertEqual(list(paths), ["Executable", "Log file", "Config file"])
        self.assertTrue(paths["Executable"].endswith("publisher.py"), paths["Executable"])
        self.assertTrue(paths["Log file"].endswith("sensecap-weathercloud-publisher.log"), paths["Log file"])
        self.assertTrue(paths["Config file"].endswith(".ini"), paths["Config file"])
        for label, value in paths.items():
            with self.subTest(label=label):
                # The daemons are Ubuntu-only, so their defaults are POSIX
                # absolute paths — but this suite also runs on a Windows
                # dev box, where ntpath.isabs() rejects a bare-slash path.
                # Accept either convention rather than pinning the test to
                # whichever OS happens to be running it.
                self.assertTrue(
                    posixpath.isabs(value) or ntpath.isabs(value),
                    f"{label} is not an absolute path: {value}",
                )

    def test_paths_follow_environment_overrides(self):
        """A run against a non-default config/log location must report the files actually in use, not the installed defaults."""
        with mock.patch.dict(os.environ, {"SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG": os.path.join(os.sep, "custom", "x.ini"),
                                          "SENSECAP_WEATHERCLOUD_PUBLISHER_LOG_DIR": os.path.join(os.sep, "custom", "logs")}):
            paths = status_report.daemon_paths()

        self.assertEqual(paths["Config file"], os.path.join(os.sep, "custom", "x.ini"))
        self.assertEqual(paths["Log file"], os.path.join(os.sep, "custom", "logs", "sensecap-weathercloud-publisher.log"))

    def test_log_path_matches_the_file_the_logger_actually_opens(self):
        """The reported log path must be the one DailyRotatingLogger writes to, so the report can't drift from reality."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.dict(os.environ, {"SENSECAP_WEATHERCLOUD_PUBLISHER_LOG_DIR": tmpdir}):
                reported = status_report.daemon_paths()["Log file"]
            logger = daemon_logging.DailyRotatingLogger("sensecap-weathercloud-publisher", log_dir=tmpdir)
            try:
                actual = logger.active_path
            finally:
                # Close before the TemporaryDirectory is torn down —
                # Windows refuses to unlink a file that is still open.
                logger.close()

            self.assertEqual(reported, actual)


class MainIncludesPathsTests(unittest.TestCase):
    """Confirms main() actually surfaces daemon_paths() in what it prints, in both of its outcomes."""

    def _run_main(self, state):
        """Run main() with load_status mocked to `state`, returning its printed output."""
        with mock.patch.object(daemon_status, "load_status", return_value=state), \
             mock.patch("sys.stdout", io.StringIO()) as out:
            status_report.main()
        return out.getvalue()

    def test_paths_are_printed_for_a_running_daemon(self):
        """The normal report must carry the Paths block."""
        output = self._run_main(daemon_status.StatusTracker._default_state())

        self.assertIn("Paths:", output)
        for value in status_report.daemon_paths().values():
            self.assertIn(value, output)

    def test_paths_are_printed_even_when_no_status_was_ever_recorded(self):
        """A daemon that has never run still has paths — and that's exactly when knowing which .ini it reads matters most."""
        output = self._run_main(None)

        self.assertIn("no status recorded yet", output)
        self.assertIn("Paths:", output)
        self.assertIn(status_report.daemon_paths()["Config file"], output)


if __name__ == "__main__":
    unittest.main()
