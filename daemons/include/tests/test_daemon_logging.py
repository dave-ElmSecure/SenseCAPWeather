import datetime
import tempfile
import unittest

import testutil  # noqa: F401

import daemon_logging


class DailyRotatingLoggerTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)

    def _make_logger(self, **kwargs):
        logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name, **kwargs)
        self.addCleanup(logger.close)
        return logger

    def _read_active(self, logger):
        with open(logger.active_path, encoding="utf-8") as f:
            return f.read()

    def test_rejects_non_positive_retention(self):
        with self.assertRaises(ValueError):
            daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name, retention_days=0)

    def test_creates_log_dir(self):
        nested = f"{self._tmpdir.name}/nested/deeper"
        logger = daemon_logging.DailyRotatingLogger("testd", log_dir=nested)
        self.addCleanup(logger.close)
        import os

        self.assertTrue(os.path.isdir(nested))

    def test_success_line_is_prefixed(self):
        logger = self._make_logger()
        logger.success("all good")
        self.assertIn("SUCCESS: all good", self._read_active(logger))

    def test_failure_line_is_prefixed(self):
        logger = self._make_logger()
        logger.failure("nope")
        self.assertIn("FAILURE: nope", self._read_active(logger))

    def test_error_line_is_prefixed(self):
        logger = self._make_logger()
        logger.error("bad")
        self.assertIn("ERROR: bad", self._read_active(logger))

    def test_warning_line_is_prefixed(self):
        logger = self._make_logger()
        logger.warning("careful")
        self.assertIn("WARNING: careful", self._read_active(logger))

    def test_info_line_is_prefixed(self):
        logger = self._make_logger()
        logger.info("fyi")
        self.assertIn("INFO: fyi", self._read_active(logger))

    def test_lines_are_timestamped(self):
        logger = self._make_logger()
        logger.info("hi")
        content = self._read_active(logger)
        # "YYYY-MM-DD HH:MM:SS.mmm PREFIX: message"
        timestamp_part = content.split(" INFO:")[0].strip()
        datetime.datetime.strptime(timestamp_part, "%Y-%m-%d %H:%M:%S.%f")

    def test_close_flushes_and_closes_handle(self):
        logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        logger.info("before close")
        logger.close()
        self.assertTrue(logger._handle.closed)
        # Calling close() again should not raise.
        logger.close()

    def test_rotation_renames_previous_day_and_starts_fresh_file(self):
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
        import os

        logger = self._make_logger(retention_days=2)
        old_date = (datetime.date.today() - datetime.timedelta(days=5)).strftime("%Y%m%d")
        old_path = os.path.join(self._tmpdir.name, f"testd-{old_date}.log")
        with open(old_path, "w") as f:
            f.write("old\n")

        logger._purge_old_logs()
        self.assertFalse(os.path.exists(old_path))

    def test_purge_keeps_recent_rotated_files(self):
        import os

        logger = self._make_logger(retention_days=10)
        recent_date = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%Y%m%d")
        recent_path = os.path.join(self._tmpdir.name, f"testd-{recent_date}.log")
        with open(recent_path, "w") as f:
            f.write("recent\n")

        logger._purge_old_logs()
        self.assertTrue(os.path.exists(recent_path))

    def test_purge_ignores_files_not_matching_this_daemons_pattern(self):
        import os

        logger = self._make_logger(retention_days=1)
        foreign_path = os.path.join(self._tmpdir.name, "otherd-20200101.log")
        with open(foreign_path, "w") as f:
            f.write("foreign\n")

        logger._purge_old_logs()
        self.assertTrue(os.path.exists(foreign_path))


if __name__ == "__main__":
    unittest.main()
