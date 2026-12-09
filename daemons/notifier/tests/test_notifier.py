"""Tests for daemons/notifier/src/notifier.py.

Covers _read_data_file()'s tolerance of a missing/corrupt file, the
alert-state file's round trip and corrupt-file handling, _run_one_check()
sending an alert once and persisting that, a failed send being left for
the next check, and main()'s config-error, --once and --test paths.
"""
import json
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import notifier
import ntfy_client

#: A notifier config with every alert on.
CFG = {"server": "https://ntfy.example.com", "topic": "t", "token": None, "priority": "high",
       "stale_minutes": 30, "battery_alerts": True, "offline_alerts": True,
       "recovery_notices": True, "remind_hours": 12, "check_interval_seconds": 60,
       "nws_alerts": False, "nws_latitude": None, "nws_longitude": None,
       "nws_check_minutes": 5, "nws_ended_notices": True}


class _TempDirTestCase(unittest.TestCase):
    """Points DATA_FILE_PATH and the log/status directories at a fresh temporary directory."""

    def setUp(self):
        """Create the temporary directory and patch the paths into it."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.data_path = os.path.join(self._tmpdir.name, "SenseCAP.data")
        patcher = mock.patch.object(notifier, "DATA_FILE_PATH", self.data_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        env_patch = mock.patch.dict(os.environ, {
            "SENSECAP_NOTIFIER_LOG_DIR": self._tmpdir.name,
            "SENSECAP_NOTIFIER_STATUS_DIR": self._tmpdir.name,
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def write_data(self, timestamp_ms, station_status=None):
        """Write a SenseCAP.data-shaped file."""
        envelope = {"timestamp_ms": timestamp_ms, "data": []}
        if station_status is not None:
            envelope["station_status"] = station_status
        with open(self.data_path, "w") as f:
            json.dump(envelope, f)


class ReadDataFileTests(_TempDirTestCase):
    """Unit tests for notifier._read_data_file()."""

    def test_missing_or_corrupt_file_is_none(self):
        """A missing file, invalid JSON, and a file without timestamp_ms all read as None."""
        self.assertIsNone(notifier._read_data_file())
        for contents in ("not json", json.dumps({"data": []})):
            with open(self.data_path, "w") as f:
                f.write(contents)
            self.assertIsNone(notifier._read_data_file())

    def test_valid_file(self):
        """A valid file yields its timestamp and station_status."""
        self.write_data(123, {"online": True})
        self.assertEqual(notifier._read_data_file(), {"timestamp_ms": 123, "station_status": {"online": True}})


class StateFileTests(_TempDirTestCase):
    """Unit tests for the alert-state file helpers."""

    def test_round_trip_and_corrupt_file(self):
        """A written state reads back; a missing or corrupt file reads as {}."""
        self.assertEqual(notifier._read_state(), {})
        notifier._write_state({"stale": {"active": True}})
        self.assertEqual(notifier._read_state(), {"stale": {"active": True}})
        with open(notifier._state_path(), "w") as f:
            f.write("[1, 2]")
        self.assertEqual(notifier._read_state(), {})


class RunOneCheckTests(_TempDirTestCase):
    """Unit tests for notifier._run_one_check()."""

    NOW = 1_800_000_000.0

    def test_stale_reading_alerts_once_and_persists(self):
        """A stale reading sends one alert, persists it, and the next check sends nothing."""
        self.write_data(int((self.NOW - 3600) * 1000))
        logger, tracker = mock.MagicMock(), mock.MagicMock()
        with mock.patch.object(ntfy_client, "send") as send:
            state = notifier._run_one_check(CFG, logger, tracker, {}, self.NOW - 7200, now=self.NOW)
            notifier._run_one_check(CFG, logger, tracker, state, self.NOW - 7200, now=self.NOW + 60)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[3], "Weather station not reporting")
        self.assertEqual(notifier._read_state()["stale"]["last_notified"], self.NOW)

    def test_failed_send_is_retried_next_check(self):
        """A send that raises NtfyError leaves the alert unannounced, so the next check tries again."""
        self.write_data(int((self.NOW - 3600) * 1000), {"online": True, "battery_low": True})
        logger, tracker = mock.MagicMock(), mock.MagicMock()
        with mock.patch.object(ntfy_client, "send", side_effect=ntfy_client.NtfyError("down")):
            state = notifier._run_one_check(CFG, logger, tracker, {}, self.NOW, now=self.NOW)
        self.assertIsNone(state["stale"]["last_notified"])
        self.assertIsNone(state["battery_low"]["last_notified"])
        logger.warning.assert_called()
        with mock.patch.object(ntfy_client, "send") as send:
            notifier._run_one_check(CFG, logger, tracker, state, self.NOW, now=self.NOW + 60)
        self.assertEqual(send.call_count, 2)

    def test_healthy_station_sends_nothing(self):
        """A fresh reading with a healthy status sends nothing and writes no state."""
        self.write_data(int((self.NOW - 60) * 1000), {"online": True, "battery_low": False})
        with mock.patch.object(ntfy_client, "send") as send:
            state = notifier._run_one_check(CFG, mock.MagicMock(), mock.MagicMock(), {}, self.NOW, now=self.NOW)
        send.assert_not_called()
        self.assertEqual(state, {})
        self.assertFalse(os.path.exists(notifier._state_path()))


class RunNwsCheckTests(_TempDirTestCase):
    """notifier._run_nws_check(), with nws_watch.fetch and ntfy_client.send patched."""

    #: CFG plus NWS alerts on.
    NWS_CFG = dict(CFG, nws_alerts=True, nws_latitude=47.6, nws_longitude=-122.3)

    #: One alert in force, as nws_watch.normalize returns it.
    ALERT = {"id": "urn:oid:1", "event": "Wind Advisory", "headline": "h", "severity": "Severe",
             "starts": None, "ends": None, "area": "", "description": "", "instruction": "", "references": []}

    def run_check(self, state, fetched, send_error=None):
        """Runs one NWS check; returns (new state, number of sends)."""
        logger = mock.Mock()
        with mock.patch("nws_watch.fetch") as fetch, mock.patch.object(ntfy_client, "send") as send:
            if isinstance(fetched, Exception):
                fetch.side_effect = fetched
            else:
                fetch.return_value = fetched
            if send_error:
                send.side_effect = send_error
            new_state = notifier._run_nws_check(self.NWS_CFG, logger, mock.Mock(), state)
        return new_state, send.call_count

    def test_new_alert_sent_once_and_persisted(self):
        """A new alert is sent with its severity's priority, saved, and not sent again."""
        state, sends = self.run_check({}, [self.ALERT])
        self.assertEqual(sends, 1)
        self.assertIn("urn:oid:1", notifier._read_state(notifier._nws_state_path())["sent"])
        self.assertEqual(self.run_check(state, [self.ALERT])[1], 0)

    def test_failed_send_is_retried(self):
        """An alert whose send failed isn't recorded, so the next check sends it."""
        state, _ = self.run_check({}, [self.ALERT], send_error=ntfy_client.NtfyError("down"))
        self.assertEqual(state, {"sent": {}})
        self.assertEqual(self.run_check(state, [self.ALERT])[1], 1)

    def test_failed_fetch_keeps_state(self):
        """A failed fetch sends nothing (in particular, no "ended" notices) and keeps the state."""
        state = {"sent": {"urn:oid:1": {"event": "Wind Advisory", "ends": None}}}
        new_state, sends = self.run_check(state, notifier.nws_watch.FetchError("down"))
        self.assertEqual((new_state, sends), (state, 0))


class MainTests(_TempDirTestCase):
    """Unit tests for notifier.main()."""

    def test_config_error_returns_1(self):
        """A config-load failure makes main() return 1."""
        with mock.patch("notifier.config.load_config", side_effect=notifier.config.ConfigError("bad")):
            self.assertEqual(notifier.main(["--once"]), 1)

    def test_once_with_no_data_file_exits_cleanly(self):
        """--once with no data file yet runs one check (no alert: the daemon only just started) and returns 0."""
        with mock.patch("notifier.config.load_config", return_value=CFG), \
             mock.patch.object(ntfy_client, "send") as send:
            self.assertEqual(notifier.main(["--once"]), 0)
        send.assert_not_called()

    def test_test_flag_sends_one_notification(self):
        """--test sends one test notification and returns 0, or 1 if it fails."""
        with mock.patch("notifier.config.load_config", return_value=CFG), \
             mock.patch.object(ntfy_client, "send") as send, mock.patch("sys.stdout"):
            self.assertEqual(notifier.main(["--test"]), 0)
        send.assert_called_once()
        with mock.patch("notifier.config.load_config", return_value=CFG), \
             mock.patch.object(ntfy_client, "send", side_effect=ntfy_client.NtfyError("x")), \
             mock.patch("sys.stderr"):
            self.assertEqual(notifier.main(["--test"]), 1)


if __name__ == "__main__":
    unittest.main()
