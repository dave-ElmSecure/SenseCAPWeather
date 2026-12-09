"""Tests for daemons/publishers/mqtt/src/publisher.py.

Covers _read_data_file()'s missing/corrupt/incomplete-file handling, the
last-published marker's round trip, _run_one_check()'s skip/unchanged/
publish/failure decisions (including that the batch it sends is the
discovery configs plus state for the reading on disk), and main()'s
config-error and --once paths.
"""
import json
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import mqtt_client
import publisher

#: Everything _run_one_check() needs from the config.
CFG = {"host": "localhost", "port": 1883, "tls": False, "username": "", "password": "",
       "client_id": "c", "discovery_prefix": "homeassistant", "topic_prefix": "sensecap",
       "device_name": "Station", "check_interval_seconds": 60, "expire_after_seconds": 1800}


class _TempDirTestCase(unittest.TestCase):
    """Points DATA_FILE_PATH and the log/status directories at a fresh temp dir."""

    def setUp(self):
        """Creates the temp dir and applies the patches for one test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        patcher = mock.patch.object(publisher, "DATA_FILE_PATH", self.data_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {
            "SENSECAP_MQTT_PUBLISHER_STATUS_DIR": self._tmpdir.name,
            "SENSECAP_MQTT_PUBLISHER_LOG_DIR": self._tmpdir.name,
        })
        env.start()
        self.addCleanup(env.stop)

    def write_data(self, envelope):
        """Writes `envelope` as the data file's JSON."""
        with open(self.data_path, "w", encoding="utf-8") as f:
            json.dump(envelope, f)


def _envelope(timestamp_ms=2000, eui="2CF7F1C072300173", status=None):
    """Returns a poller-shaped data file with one temperature point."""
    envelope = {"device_eui": eui, "timestamp_ms": timestamp_ms,
                "data": [{"points": [{"measurement_id": "4097", "measurement_value": 20}]}]}
    if status is not None:
        envelope["station_status"] = status
    return envelope


class ReadDataFileTests(_TempDirTestCase):
    """Unit tests for publisher._read_data_file()."""

    def test_missing_file_raises(self):
        """No data file at all must raise DataFileError."""
        with self.assertRaises(publisher.DataFileError):
            publisher._read_data_file()

    def test_invalid_json_raises(self):
        """A data file that isn't JSON must raise DataFileError."""
        with open(self.data_path, "w") as f:
            f.write("not json")
        with self.assertRaises(publisher.DataFileError):
            publisher._read_data_file()

    def test_missing_device_eui_raises(self):
        """The EUI is needed for every topic, so a file without one is unusable."""
        envelope = _envelope()
        del envelope["device_eui"]
        self.write_data(envelope)
        with self.assertRaises(publisher.DataFileError):
            publisher._read_data_file()

    def test_valid_file_with_and_without_status(self):
        """A valid file returns its fields; a missing or non-dict station_status becomes None."""
        self.write_data(_envelope(status={"online": True}))
        reading = publisher._read_data_file()
        self.assertEqual(reading["timestamp_ms"], 2000)
        self.assertEqual(reading["device_eui"], "2CF7F1C072300173")
        self.assertEqual(reading["station_status"], {"online": True})
        self.write_data(dict(_envelope(), station_status="bogus"))
        self.assertIsNone(publisher._read_data_file()["station_status"])


class PublishedStateTests(_TempDirTestCase):
    """Unit tests for the last-published marker helpers."""

    def test_round_trip_and_corruption(self):
        """A written timestamp reads back; a missing or corrupt marker reads as None."""
        self.assertIsNone(publisher._read_last_published_timestamp_ms())
        publisher._write_last_published_timestamp_ms(4242)
        self.assertEqual(publisher._read_last_published_timestamp_ms(), 4242)
        with open(publisher._state_path(), "w") as f:
            f.write("{")
        self.assertIsNone(publisher._read_last_published_timestamp_ms())


class RunOneCheckTests(_TempDirTestCase):
    """Unit tests for publisher._run_one_check()."""

    def setUp(self):
        """Adds a mock logger and status tracker."""
        super().setUp()
        self.logger = mock.MagicMock()
        self.status = mock.MagicMock()

    def test_missing_data_file_skips(self):
        """With no data file, nothing is published and the marker is unchanged."""
        with mock.patch.object(mqtt_client, "publish_batch") as publish:
            self.assertEqual(publisher._run_one_check(CFG, self.logger, self.status, 7), 7)
        publish.assert_not_called()
        self.logger.warning.assert_called_once()

    def test_unchanged_reading_is_not_republished(self):
        """A reading already published must not be sent again."""
        self.write_data(_envelope(timestamp_ms=1000))
        with mock.patch.object(mqtt_client, "publish_batch") as publish:
            self.assertEqual(publisher._run_one_check(CFG, self.logger, self.status, 1000), 1000)
        publish.assert_not_called()

    def test_new_reading_publishes_configs_then_state_and_updates_marker(self):
        """A new reading sends its discovery configs and state, then records the marker."""
        self.write_data(_envelope(status={"online": True, "battery_low": False, "battery_percent": 90}))
        with mock.patch.object(mqtt_client, "publish_batch", return_value=1) as publish:
            result = publisher._run_one_check(CFG, self.logger, self.status, 1000)
        self.assertEqual(result, 2000)
        self.assertEqual(publisher._read_last_published_timestamp_ms(), 2000)
        messages = publish.call_args.args[3]
        topics = [topic for topic, _, _ in messages]
        self.assertIn("homeassistant/sensor/sensecap_2cf7f1c072300173/temperature/config", topics)
        self.assertIn("homeassistant/binary_sensor/sensecap_2cf7f1c072300173/online/config", topics)
        self.assertEqual(topics[-1], "sensecap/2cf7f1c072300173/state")
        state = json.loads(messages[-1][1])
        self.assertEqual(state["temperature"], 20.0)
        self.assertEqual(state["battery"], 90)

    def test_publish_failure_keeps_marker(self):
        """A failed publish leaves the marker alone so the reading is retried."""
        self.write_data(_envelope())
        with mock.patch.object(mqtt_client, "publish_batch",
                               side_effect=mqtt_client.MQTTPublishError("down")):
            self.assertEqual(publisher._run_one_check(CFG, self.logger, self.status, 1000), 1000)
        self.assertIsNone(publisher._read_last_published_timestamp_ms())
        self.logger.warning.assert_called_once()


class MainTests(_TempDirTestCase):
    """Unit tests for publisher.main()."""

    def test_config_error_returns_1(self):
        """A config error must make main() return 1."""
        with mock.patch("publisher.config.load_config", side_effect=publisher.config.ConfigError("bad")):
            self.assertEqual(publisher.main(["--once"]), 1)

    def test_once_with_no_data_file_exits_cleanly(self):
        """--once with no data file yet must still exit 0."""
        with mock.patch("publisher.config.load_config", return_value=CFG):
            self.assertEqual(publisher.main(["--once"]), 0)


if __name__ == "__main__":
    unittest.main()
