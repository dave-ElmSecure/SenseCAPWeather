import json
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import poller
import sensecap_client


class ReadLastWrittenTimestampTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        patcher = mock.patch.object(poller, "DATA_FILE_PATH", self._data_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_file_returns_none(self):
        self.assertIsNone(poller._read_last_written_timestamp_ms())

    def test_valid_file_returns_timestamp(self):
        with open(self._data_path, "w") as f:
            json.dump({"timestamp_ms": 12345}, f)
        self.assertEqual(poller._read_last_written_timestamp_ms(), 12345)

    def test_corrupt_file_returns_none(self):
        with open(self._data_path, "w") as f:
            f.write("not json")
        self.assertIsNone(poller._read_last_written_timestamp_ms())

    def test_missing_field_returns_none(self):
        with open(self._data_path, "w") as f:
            json.dump({"data": []}, f)
        self.assertIsNone(poller._read_last_written_timestamp_ms())


class WriteDataFileTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        patcher = mock.patch.object(poller, "DATA_FILE_PATH", self._data_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_writes_envelope_with_expected_fields(self):
        payload = {"data": [{"points": [{"measurement_id": 4097}]}]}
        poller._write_data_file(payload, "EUI123", 1704067200000)

        with open(self._data_path) as f:
            envelope = json.load(f)
        self.assertEqual(envelope["device_eui"], "EUI123")
        self.assertEqual(envelope["timestamp_ms"], 1704067200000)
        self.assertEqual(envelope["timestamp"], "2024-01-01T00:00:00.000Z")
        self.assertEqual(envelope["data"], payload["data"])
        self.assertIn("polled_at", envelope)

    def test_file_is_world_readable(self):
        import stat

        poller._write_data_file({"data": []}, "EUI", 1704067200000)
        mode = stat.S_IMODE(os.stat(self._data_path).st_mode)
        self.assertEqual(mode & 0o644, 0o644)

    def test_missing_data_key_defaults_to_empty_list(self):
        poller._write_data_file({}, "EUI", 1704067200000)
        with open(self._data_path) as f:
            envelope = json.load(f)
        self.assertEqual(envelope["data"], [])

    def test_write_is_atomic_no_leftover_tmp_file_on_success(self):
        poller._write_data_file({"data": []}, "EUI", 1704067200000)
        leftovers = [name for name in os.listdir(self._tmpdir.name) if name != "SenseCAP.data"]
        self.assertEqual(leftovers, [])


class RunOnePollTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        patcher = mock.patch.object(poller, "DATA_FILE_PATH", self._data_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = {
            "host": "https://example.com/api",
            "api_id": "id",
            "api_key": "key",
            "device_eui": "EUI",
            "poll_interval_seconds": 360,
        }
        self.logger = mock.MagicMock()
        self.status_tracker = mock.MagicMock()

    def test_failed_poll_keeps_last_timestamp_and_schedules_now_plus_interval(self):
        with mock.patch.object(sensecap_client, "fetch_latest_telemetry", side_effect=sensecap_client.TelemetryError("down")), \
             mock.patch("time.time", return_value=1000.0):
            new_ts, next_poll_at = poller._run_one_poll(self.cfg, self.logger, self.status_tracker, last_timestamp_ms=999)
        self.assertEqual(new_ts, 999)
        self.assertEqual(next_poll_at, 1000.0 + 360)
        self.assertFalse(os.path.exists(self._data_path))

    def test_unchanged_reading_does_not_rewrite_file_and_schedules_now_plus_interval(self):
        payload = {"data": []}
        with mock.patch.object(sensecap_client, "fetch_latest_telemetry", return_value=(payload, 5000)), \
             mock.patch("time.time", return_value=1000.0):
            new_ts, next_poll_at = poller._run_one_poll(self.cfg, self.logger, self.status_tracker, last_timestamp_ms=5000)
        self.assertEqual(new_ts, 5000)
        self.assertEqual(next_poll_at, 1000.0 + 360)
        self.assertFalse(os.path.exists(self._data_path))

    def test_new_reading_writes_file_and_schedules_from_reading_timestamp(self):
        now = 1_800_000_000.0
        reading_ts_ms = round(now * 1000) - 60_000  # 1 minute before "now"
        payload = {"data": [{"points": [{"measurement_id": 4097}]}]}
        with mock.patch.object(sensecap_client, "fetch_latest_telemetry", return_value=(payload, reading_ts_ms)), \
             mock.patch("time.time", return_value=now):
            new_ts, next_poll_at = poller._run_one_poll(self.cfg, self.logger, self.status_tracker, last_timestamp_ms=None)
        self.assertEqual(new_ts, reading_ts_ms)
        self.assertEqual(next_poll_at, (reading_ts_ms / 1000) + 360)
        self.assertTrue(os.path.exists(self._data_path))

    def test_stale_reading_timestamp_falls_back_to_now_plus_interval(self):
        now = 1_800_000_000.0
        # A reading timestamp far enough in the past that now+interval would
        # already be later than reading_ts/1000 + interval.
        reading_ts_ms = round((now - 10_000) * 1000)
        payload = {"data": []}
        with mock.patch.object(sensecap_client, "fetch_latest_telemetry", return_value=(payload, reading_ts_ms)), \
             mock.patch("time.time", return_value=now):
            _, next_poll_at = poller._run_one_poll(self.cfg, self.logger, self.status_tracker, last_timestamp_ms=None)
        self.assertEqual(next_poll_at, now + 360)


class MainTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        data_patcher = mock.patch.object(poller, "DATA_FILE_PATH", self._data_path)
        data_patcher.start()
        self.addCleanup(data_patcher.stop)
        env_patch = mock.patch.dict(os.environ, {
            "SENSECAP_POLLER_LOG_DIR": self._tmpdir.name,
            "SENSECAP_POLLER_STATUS_DIR": self._tmpdir.name,
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_config_error_returns_1(self):
        with mock.patch("poller.config.load_config", side_effect=poller.config.ConfigError("bad config")):
            exit_code = poller.main(["--once"])
        self.assertEqual(exit_code, 1)

    def test_once_flag_runs_a_single_poll_and_exits(self):
        cfg = {
            "host": "https://example.com/api", "api_id": "id", "api_key": "key",
            "device_eui": "EUI", "poll_interval_seconds": 360,
        }
        payload = {"data": [{"points": [{"measurement_id": 4097}]}]}
        with mock.patch("poller.config.load_config", return_value=cfg), \
             mock.patch.object(sensecap_client, "fetch_latest_telemetry", return_value=(payload, 1704067200000)):
            exit_code = poller.main(["--once"])
        self.assertEqual(exit_code, 0)
        self.assertTrue(os.path.exists(self._data_path))


if __name__ == "__main__":
    unittest.main()
