"""Tests for daemons/include/src/daemon_logging.py.

Covers DailyRotatingLogger's constructor validation and directory
creation, each public logging method's prefix, timestamp formatting,
close()'s idempotency, day-boundary rotation (renaming the previous
file and starting a fresh one), and _purge_old_logs()'s retention-window
deletion (including that it never touches another daemon's log files).
"""
import datetime
import os
import tempfile
import unittest

import testutil  # noqa: F401

import daemon_logging


class DailyRotatingLoggerTests(unittest.TestCase):
    """Unit tests for daemon_logging.DailyRotatingLogger."""

    def setUp(self):
        """Create a fresh temporary directory to back each test's log files."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)

    def _make_logger(self, **kwargs):
        """Construct a DailyRotatingLogger rooted at this test's temporary directory, registering it for cleanup."""
        logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name, **kwargs)
        self.addCleanup(logger.close)
        return logger

    def _read_active(self, logger):
        """Return the full text currently written to `logger`'s active log file."""
        with open(logger.active_path, encoding="utf-8") as f:
            return f.read()

    def test_rejects_non_positive_retention(self):
        """A retention_days of 0 (or less) must raise ValueError."""
        with self.assertRaises(ValueError):
            daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name, retention_days=0)

    def test_creates_log_dir(self):
        """A log_dir that doesn't exist yet (including missing parents) must be created automatically."""
        nested = f"{self._tmpdir.name}/nested/deeper"
        logger = daemon_logging.DailyRotatingLogger("testd", log_dir=nested)
        self.addCleanup(logger.close)
        import os

        self.assertTrue(os.path.isdir(nested))

    def test_success_line_is_prefixed(self):
        """success() must write a line prefixed "SUCCESS: "."""
        logger = self._make_logger()
        logger.success("all good")
        self.assertIn("SUCCESS: all good", self._read_active(logger))

    def test_failure_line_is_prefixed(self):
        """failure() must write a line prefixed "FAILURE: "."""
        logger = self._make_logger()
        logger.failure("nope")
        self.assertIn("FAILURE: nope", self._read_active(logger))

    def test_error_line_is_prefixed(self):
        """error() must write a line prefixed "ERROR: "."""
        logger = self._make_logger()
        logger.error("bad")
        self.assertIn("ERROR: bad", self._read_active(logger))

    def test_warning_line_is_prefixed(self):
        """warning() must write a line prefixed "WARNING: "."""
        logger = self._make_logger()
        logger.warning("careful")
        self.assertIn("WARNING: careful", self._read_active(logger))

    def test_info_line_is_prefixed(self):
        """info() must write a line prefixed "INFO: "."""
        logger = self._make_logger()
        logger.info("fyi")
        self.assertIn("INFO: fyi", self._read_active(logger))

    def test_lines_are_timestamped(self):
        """Every log line must begin with a "YYYY-MM-DD HH:MM:SS.mmm" timestamp parseable by strptime."""
        logger = self._make_logger()
        logger.info("hi")
        content = self._read_active(logger)
        # "YYYY-MM-DD HH:MM:SS.mmm PREFIX: message"
        timestamp_part = content.split(" INFO:")[0].strip()
        datetime.datetime.strptime(timestamp_part, "%Y-%m-%d %H:%M:%S.%f")

    def test_close_flushes_and_closes_handle(self):
        """close() must close the underlying file handle, and calling it a second time must not raise."""
        logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        logger.info("before close")
        logger.close()
        self.assertTrue(logger._handle.closed)
        # Calling close() again should not raise.
        logger.close()

    def test_rotation_renames_previous_day_and_starts_fresh_file(self):
        """Once the logger's tracked date is stale, the next write must rename the old file to include that date and start a new active file."""
        logger = self._make_logger()
        logger.info("yesterday's line")
        yesterday = datetime.date.today() - datetime.timedelta(days=1)
        # Simulate the active file belonging to yesterday, without mocking
        # datetime itself — the next write's real "today" then naturally
        # differs, triggering rotation.
        logger._current_date = yesterday
        logger.info("today's line")

        rotated_name = f"testd-{yesterday.strftime('%Y%m%d')}.log"
        import os

        self.assertIn(rotated_name, os.listdir(self._tmpdir.name))
        self.assertIn("today's line", self._read_active(logger))

    def test_purge_deletes_rotated_files_beyond_retention(self):
        """A rotated log file older than the retention window must be deleted by _purge_old_logs()."""
        import os

        logger = self._make_logger(retention_days=2)
        old_date = (datetime.date.today() - datetime.timedelta(days=5)).strftime("%Y%m%d")
        old_path = os.path.join(self._tmpdir.name, f"testd-{old_date}.log")
        with open(old_path, "w") as f:
            f.write("old\n")

        logger._purge_old_logs()
        self.assertFalse(os.path.exists(old_path))

    def test_purge_keeps_recent_rotated_files(self):
        """A rotated log file within the retention window must be left alone by _purge_old_logs()."""
        import os

        logger = self._make_logger(retention_days=10)
        recent_date = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%Y%m%d")
        recent_path = os.path.join(self._tmpdir.name, f"testd-{recent_date}.log")
        with open(recent_path, "w") as f:
            f.write("recent\n")

        logger._purge_old_logs()
        self.assertTrue(os.path.exists(recent_path))

    def test_purge_ignores_files_not_matching_this_daemons_pattern(self):
        """A log file belonging to a different daemon name must never be touched by _purge_old_logs()."""
        import os

        logger = self._make_logger(retention_days=1)
        foreign_path = os.path.join(self._tmpdir.name, "otherd-20200101.log")
        with open(foreign_path, "w") as f:
            f.write("foreign\n")

        logger._purge_old_logs()
        self.assertTrue(os.path.exists(foreign_path))


class ActiveLogPathTests(unittest.TestCase):
    """Unit tests for the module-level active_log_path() helper."""

    def test_builds_the_conventional_log_filename(self):
        """The path must be <log_dir>/<daemon_name>.log."""
        self.assertEqual(
            daemon_logging.active_log_path("sensecap-poller", os.path.join(os.sep, "var", "log", "sensecap-weather")),
            os.path.join(os.sep, "var", "log", "sensecap-weather", "sensecap-poller.log"),
        )

    def test_matches_the_path_the_logger_opens(self):
        """The helper exists so callers can name the log file without opening it — it must agree with the logger itself."""
        with tempfile.TemporaryDirectory() as tmpdir:
            logger = daemon_logging.DailyRotatingLogger("testd", log_dir=tmpdir)
            try:
                actual = logger.active_path
            finally:
                # Close before the TemporaryDirectory is torn down —
                # Windows refuses to unlink a file that is still open.
                logger.close()

            self.assertEqual(daemon_logging.active_log_path("testd", tmpdir), actual)

    def test_does_not_require_the_file_or_directory_to_exist(self):
        """A daemon that has never run still has a well-defined log path, which a status report must be able to print."""
        missing = os.path.join(os.sep, "nonexistent", "dir")

        self.assertEqual(
            daemon_logging.active_log_path("testd", missing),
            os.path.join(missing, "testd.log"),
        )


if __name__ == "__main__":
    unittest.main()
