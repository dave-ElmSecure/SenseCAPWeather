import json
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import aprs_client
import publisher


class ReadDataFileTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        patcher = mock.patch.object(publisher, "DATA_FILE_PATH", self._data_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_file_raises_data_file_error(self):
        with self.assertRaises(publisher.DataFileError):
            publisher._read_data_file()

    def test_invalid_json_raises(self):
        with open(self._data_path, "w") as f:
            f.write("not json")
        with self.assertRaises(publisher.DataFileError):
            publisher._read_data_file()

    def test_valid_file_returns_timestamp_and_data(self):
        with open(self._data_path, "w") as f:
            json.dump({"timestamp_ms": 123, "data": [{"points": []}]}, f)
        timestamp_ms, data = publisher._read_data_file()
        self.assertEqual(timestamp_ms, 123)
        self.assertEqual(data, [{"points": []}])


class PublishedStateTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        env_patch = mock.patch.dict(os.environ, {"SENSECAP_CWOP_PUBLISHER_STATUS_DIR": self._tmpdir.name})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_missing_state_file_returns_none(self):
        self.assertIsNone(publisher._read_last_published_timestamp_ms())

    def test_write_then_read_round_trips(self):
        publisher._write_last_published_timestamp_ms(4242)
        self.assertEqual(publisher._read_last_published_timestamp_ms(), 4242)


class RunOneCheckTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        data_patcher = mock.patch.object(publisher, "DATA_FILE_PATH", self._data_path)
        data_patcher.start()
        self.addCleanup(data_patcher.stop)
        env_patch = mock.patch.dict(os.environ, {"SENSECAP_CWOP_PUBLISHER_STATUS_DIR": self._tmpdir.name})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.cfg = {"station_id": "CW1234", "passcode": "-1", "latitude": 1.0, "longitude": 2.0,
                    "host": "cwop.aprs.net", "port": 14580, "check_interval_seconds": 60}
        self.logger = mock.MagicMock()
        self.status_tracker = mock.MagicMock()

    def _write_data(self, timestamp_ms, data):
        with open(self._data_path, "w") as f:
            json.dump({"timestamp_ms": timestamp_ms, "data": data}, f)

    def test_missing_data_file_skips_check(self):
        result = publisher._run_one_check(self.cfg, self.logger, self.status_tracker, last_published_timestamp_ms=None)
        self.assertIsNone(result)
        self.logger.warning.assert_called_once()

    def test_unchanged_reading_is_not_republished(self):
        self._write_data(1000, [])
        with mock.patch.object(aprs_client, "publish") as publish:
            result = publisher._run_one_check(self.cfg, self.logger, self.status_tracker, last_published_timestamp_ms=1000)
        self.assertEqual(result, 1000)
        publish.assert_not_called()

    def test_new_reading_is_published_and_marker_updated(self):
        channel = {"points": [{"measurement_id": "4097", "measurement_value": 20, "time": "t"}]}
        self._write_data(2000, [channel])
        with mock.patch.object(aprs_client, "publish", return_value="# logresp ok"):
            result = publisher._run_one_check(self.cfg, self.logger, self.status_tracker, last_published_timestamp_ms=1000)
        self.assertEqual(result, 2000)
        self.assertEqual(publisher._read_last_published_timestamp_ms(), 2000)
        self.logger.success.assert_called_once()

    def test_publish_failure_keeps_last_marker_unchanged(self):
        channel = {"points": [{"measurement_id": "4097", "measurement_value": 20, "time": "t"}]}
        self._write_data(2000, [channel])
        with mock.patch.object(aprs_client, "publish", side_effect=aprs_client.CWOPPublishError("boom")):
            result = publisher._run_one_check(self.cfg, self.logger, self.status_tracker, last_published_timestamp_ms=1000)
        self.assertEqual(result, 1000)
        self.assertIsNone(publisher._read_last_published_timestamp_ms())


class MainTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        data_patcher = mock.patch.object(publisher, "DATA_FILE_PATH", self._data_path)
        data_patcher.start()
        self.addCleanup(data_patcher.stop)
        env_patch = mock.patch.dict(os.environ, {
            "SENSECAP_CWOP_PUBLISHER_LOG_DIR": self._tmpdir.name,
            "SENSECAP_CWOP_PUBLISHER_STATUS_DIR": self._tmpdir.name,
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_calc_passcode_flag_short_circuits_before_config(self):
        with mock.patch("publisher.config.load_config") as load_config, \
             mock.patch("builtins.print") as fake_print:
            exit_code = publisher.main(["--calc-passcode", "N0CALL"])
        self.assertEqual(exit_code, 0)
        load_config.assert_not_called()
        fake_print.assert_called_once()

    def test_config_error_returns_1(self):
        with mock.patch("publisher.config.load_config", side_effect=publisher.config.ConfigError("bad")):
            self.assertEqual(publisher.main(["--once"]), 1)

    def test_once_flag_with_no_data_file_still_exits_cleanly(self):
        cfg = {"station_id": "CW1234", "passcode": "-1", "latitude": 1.0, "longitude": 2.0,
               "host": "cwop.aprs.net", "port": 14580, "check_interval_seconds": 60}
        with mock.patch("publisher.config.load_config", return_value=cfg):
            self.assertEqual(publisher.main(["--once"]), 0)


if __name__ == "__main__":
    unittest.main()
