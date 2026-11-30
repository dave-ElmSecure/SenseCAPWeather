"""Tests for daemons/publishers/openweathermap/src/publisher.py.

Covers _read_data_file()'s missing/corrupt/incomplete-file handling,
the last-published-timestamp state file's read/write round trip and
corrupt-file handling, _run_one_check()'s missing-data/unchanged/
new-reading/publish-failure scheduling decisions, the upload-interval rate limit,
station registration, and the 2-hour age limit, and main()'s
config-error and --once end-to-end paths.
"""
import json
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import publisher
import owm_client as openweathermap


class ReadDataFileTests(unittest.TestCase):
    """Unit tests for publisher._read_data_file()."""

    def setUp(self):
        """Redirect publisher.DATA_FILE_PATH to a fresh temporary path for the duration of each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        patcher = mock.patch.object(publisher, "DATA_FILE_PATH", self._data_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_file_raises_data_file_error(self):
        """With no data file at all, the function must raise DataFileError."""
        with self.assertRaises(publisher.DataFileError):
            publisher._read_data_file()

    def test_invalid_json_raises(self):
        """A data file containing invalid JSON must raise DataFileError."""
        with open(self._data_path, "w") as f:
            f.write("not json")
        with self.assertRaises(publisher.DataFileError):
            publisher._read_data_file()

    def test_missing_field_raises(self):
        """A data file missing the timestamp_ms field must raise DataFileError."""
        with open(self._data_path, "w") as f:
            json.dump({"data": []}, f)
        with self.assertRaises(publisher.DataFileError):
            publisher._read_data_file()

    def test_valid_file_returns_timestamp_and_data(self):
        """A valid data file must return its (timestamp_ms, data) fields."""
        with open(self._data_path, "w") as f:
            json.dump({"timestamp_ms": 123, "data": [{"points": []}]}, f)
        timestamp_ms, data = publisher._read_data_file()
        self.assertEqual(timestamp_ms, 123)
        self.assertEqual(data, [{"points": []}])


class PublishedStateTests(unittest.TestCase):
    """Unit tests for publisher's last-published-timestamp state file helpers."""

    def setUp(self):
        """Redirect this daemon's status directory to a fresh temporary path for the duration of each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        env_patch = mock.patch.dict(os.environ, {"SENSECAP_OWM_PUBLISHER_STATUS_DIR": self._tmpdir.name})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_missing_state_file_returns_none(self):
        """With no state file yet, _read_last_published_timestamp_ms() must return None."""
        self.assertIsNone(publisher._read_last_published_timestamp_ms())

    def test_write_then_read_round_trips(self):
        """A written timestamp must be readable back unchanged."""
        publisher._write_last_published_timestamp_ms(4242)
        self.assertEqual(publisher._read_last_published_timestamp_ms(), 4242)

    def test_corrupt_state_file_returns_none(self):
        """A state file containing invalid JSON must read back as None rather than raising."""
        with open(publisher._state_path(), "w") as f:
            f.write("not json")
        self.assertIsNone(publisher._read_last_published_timestamp_ms())


class RunOneCheckTests(unittest.TestCase):
    """Unit tests for publisher._run_one_check()."""

    def setUp(self):
        """Redirect publisher.DATA_FILE_PATH and the status directory to a fresh temporary path, and set up a fake config/logger/status_tracker."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        data_patcher = mock.patch.object(publisher, "DATA_FILE_PATH", self._data_path)
        data_patcher.start()
        self.addCleanup(data_patcher.stop)
        env_patch = mock.patch.dict(os.environ, {"SENSECAP_OWM_PUBLISHER_STATUS_DIR": self._tmpdir.name})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.cfg = {"host": "https://example.com/upload", "api_key": "secret", "station_id": "K1",
                    "external_id": "e", "station_name": "n", "latitude": 1.0, "longitude": 2.0, "altitude": 0.0,
                    "check_interval_seconds": 60, "upload_interval_seconds": 300}
        self.logger = mock.MagicMock()
        self.status_tracker = mock.MagicMock()
        self.rate_limit = publisher.RateLimit(300)
        # Readings below are timestamped around 2000 ms; "now" is a few
        # minutes later, well inside the 2-hour age limit.
        self.now = 600.0

    def _write_data(self, timestamp_ms, data):
        """Write a minimal SenseCAP.data-shaped file with the given timestamp/data."""
        with open(self._data_path, "w") as f:
            json.dump({"timestamp_ms": timestamp_ms, "data": data}, f)

    def test_missing_data_file_skips_check(self):
        """With no data file present, the check must be skipped (returning the unchanged last-published timestamp) and log a warning."""
        result = publisher._run_one_check(
            self.cfg, self.logger, self.status_tracker, None, self.rate_limit, now=self.now
        )
        self.assertIsNone(result)
        self.logger.warning.assert_called_once()

    def test_unchanged_reading_is_not_republished(self):
        """A reading whose timestamp matches the last published one must not trigger a publish call."""
        self._write_data(1000, [])
        with mock.patch.object(openweathermap, "publish") as publish:
            result = publisher._run_one_check(
                self.cfg, self.logger, self.status_tracker, 1000, self.rate_limit, now=self.now
            )
        self.assertEqual(result, 1000)
        publish.assert_not_called()

    def test_new_reading_is_published_and_marker_updated(self):
        """A genuinely new reading must be published, and the last-published-timestamp marker must be updated to match."""
        channel = {"points": [{"measurement_id": "4097", "measurement_value": 20, "time": "t"}]}
        self._write_data(2000, [channel])
        with mock.patch.object(openweathermap, "publish", return_value="OK"):
            result = publisher._run_one_check(
                self.cfg, self.logger, self.status_tracker, 1000, self.rate_limit, now=self.now
            )
        self.assertEqual(result, 2000)
        self.assertEqual(publisher._read_last_published_timestamp_ms(), 2000)
        self.logger.success.assert_called_once()

    def test_publish_failure_keeps_last_marker_unchanged(self):
        """A failed publish attempt must leave the last-published-timestamp marker untouched, so the same reading is retried next time."""
        channel = {"points": [{"measurement_id": "4097", "measurement_value": 20, "time": "t"}]}
        self._write_data(2000, [channel])
        with mock.patch.object(openweathermap, "publish", side_effect=openweathermap.OwmPublishError("boom")):
            result = publisher._run_one_check(
                self.cfg, self.logger, self.status_tracker, 1000, self.rate_limit, now=self.now
            )
        self.assertEqual(result, 1000)
        self.assertIsNone(publisher._read_last_published_timestamp_ms())

    def test_accepted_upload_holds_the_next_for_the_upload_interval(self):
        """After an accepted upload, a newer reading is held until upload_interval_seconds have passed, then published."""
        channel = {"points": [{"measurement_id": "4097", "measurement_value": 20, "time": "t"}]}
        self._write_data(2000, [channel])
        with mock.patch.object(openweathermap, "publish", return_value="OK"):
            publisher._run_one_check(self.cfg, self.logger, self.status_tracker, 1000, self.rate_limit, now=self.now)
        self.assertEqual(self.rate_limit.not_before, self.now + 300)

        self._write_data(3000, [channel])
        with mock.patch.object(openweathermap, "publish", return_value="OK") as publish:
            held = publisher._run_one_check(
                self.cfg, self.logger, self.status_tracker, 2000, self.rate_limit, now=self.now + 60
            )
            self.assertEqual(held, 2000)
            publish.assert_not_called()
            later = publisher._run_one_check(
                self.cfg, self.logger, self.status_tracker, 2000, self.rate_limit,
                now=self.now + 300,
            )
        self.assertEqual(later, 3000)
        publish.assert_called_once()

    def test_registers_once_when_no_station_id(self):
        """With no station_id, the first upload registers the station, remembers the ID, and later ones reuse it."""
        self.cfg["station_id"] = None
        channel = {"points": [{"measurement_id": "4097", "measurement_value": 20, "time": "t"}]}
        self._write_data(2000, [channel])
        with mock.patch.object(openweathermap, "register_station", return_value="new-id") as register, \
             mock.patch.object(openweathermap, "publish", return_value="HTTP 204") as publish:
            publisher._run_one_check(self.cfg, self.logger, self.status_tracker, 1000, self.rate_limit, now=self.now)
            self._write_data(3000, [channel])
            publisher._run_one_check(self.cfg, self.logger, self.status_tracker, 2000, publisher.RateLimit(300),
                                     now=self.now)
        register.assert_called_once()
        self.assertEqual([c.args[3] for c in publish.call_args_list], ["new-id", "new-id"])
        self.assertEqual(publisher._read_registered_station_id(), "new-id")

    def test_failed_registration_retries_next_check(self):
        """A failed registration leaves the reading unpublished and nothing remembered."""
        self.cfg["station_id"] = None
        channel = {"points": [{"measurement_id": "4097", "measurement_value": 20, "time": "t"}]}
        self._write_data(2000, [channel])
        with mock.patch.object(openweathermap, "register_station", side_effect=openweathermap.OwmPublishError("401")), \
             mock.patch.object(openweathermap, "publish") as publish:
            result = publisher._run_one_check(
                self.cfg, self.logger, self.status_tracker, 1000, self.rate_limit, now=self.now
            )
        self.assertEqual(result, 1000)
        publish.assert_not_called()
        self.assertIsNone(publisher._read_registered_station_id())

    def test_reading_older_than_two_hours_is_skipped_not_retried(self):
        """A reading older than MAX_OBSERVATION_AGE_SECONDS is not sent, but is marked handled so it isn't retried every check."""
        channel = {"points": [{"measurement_id": "4097", "measurement_value": 20, "time": "t"}]}
        self._write_data(2000, [channel])
        now = 2 + publisher.MAX_OBSERVATION_AGE_SECONDS + 1
        with mock.patch.object(openweathermap, "publish") as publish:
            result = publisher._run_one_check(
                self.cfg, self.logger, self.status_tracker, 1000, self.rate_limit, now=now
            )
        publish.assert_not_called()
        self.assertEqual(result, 2000)
        self.assertEqual(publisher._read_last_published_timestamp_ms(), 2000)
        self.logger.warning.assert_called_once()


class MainTests(unittest.TestCase):
    """Unit tests for publisher.main()."""

    def setUp(self):
        """Redirect publisher.DATA_FILE_PATH and the log/status directory environment variables to a fresh temporary directory for each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        data_patcher = mock.patch.object(publisher, "DATA_FILE_PATH", self._data_path)
        data_patcher.start()
        self.addCleanup(data_patcher.stop)
        env_patch = mock.patch.dict(os.environ, {
            "SENSECAP_OWM_PUBLISHER_LOG_DIR": self._tmpdir.name,
            "SENSECAP_OWM_PUBLISHER_STATUS_DIR": self._tmpdir.name,
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_config_error_returns_1(self):
        """A config-load failure must make main() return exit code 1."""
        with mock.patch("publisher.config.load_config", side_effect=publisher.config.ConfigError("bad")):
            self.assertEqual(publisher.main(["--once"]), 1)

    def test_once_flag_with_no_data_file_still_exits_cleanly(self):
        """With --once and no data file present yet, main() must still exit cleanly with code 0 rather than crashing."""
        cfg = {"host": "h", "api_key": "k", "station_id": "K1", "external_id": "e", "station_name": "n",
               "latitude": None, "longitude": None, "altitude": 0.0, "check_interval_seconds": 60,
               "upload_interval_seconds": 300}
        with mock.patch("publisher.config.load_config", return_value=cfg):
            self.assertEqual(publisher.main(["--once"]), 0)


if __name__ == "__main__":
    unittest.main()
