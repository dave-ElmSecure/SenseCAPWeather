"""Tests for daemons/notifier/src/config.py.

Covers load_config()'s missing-file/section/topic validation, the
defaults for every optional setting, range checks, priority and yes/no
parsing, and config_path()'s environment-variable override.
"""
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import config

#: The smallest valid config: just a topic, and the three sections.
MINIMAL = "[ntfy]\ntopic = my-weather-alerts\n[alerts]\n[notifier]\n"


class LoadConfigTests(unittest.TestCase):
    """Unit tests for config.load_config()."""

    def _write_ini(self, contents):
        """Write `contents` to a fresh temporary notifier.ini and return its path."""
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "notifier.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def test_missing_file_raises(self):
        """A path with no file must raise ConfigError."""
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/notifier.ini")

    def test_missing_sections_raise(self):
        """Each of [ntfy], [alerts], [notifier] is required."""
        for contents in ("[alerts]\n[notifier]\n", "[ntfy]\ntopic = t\n[notifier]\n", "[ntfy]\ntopic = t\n[alerts]\n"):
            with self.assertRaises(config.ConfigError):
                config.load_config(self._write_ini(contents))

    def test_missing_or_placeholder_topic_raises(self):
        """A blank topic, or the template's YOUR_TOPIC placeholder, is rejected."""
        for topic in ("", "YOUR_TOPIC"):
            with self.assertRaises(config.ConfigError):
                config.load_config(self._write_ini(f"[ntfy]\ntopic = {topic}\n[alerts]\n[notifier]\n"))

    def test_topic_with_slash_raises(self):
        """A topic containing '/' would change the URL path, so it's rejected."""
        with self.assertRaises(config.ConfigError):
            config.load_config(self._write_ini("[ntfy]\ntopic = a/b\n[alerts]\n[notifier]\n"))

    def test_defaults(self):
        """Every optional setting falls back to its documented default."""
        cfg = config.load_config(self._write_ini(MINIMAL))
        self.assertEqual(cfg["server"], config.DEFAULT_SERVER)
        self.assertEqual(cfg["topic"], "my-weather-alerts")
        self.assertIsNone(cfg["token"])
        self.assertEqual(cfg["priority"], config.DEFAULT_PRIORITY)
        self.assertEqual(cfg["stale_minutes"], config.DEFAULT_STALE_MINUTES)
        self.assertTrue(cfg["battery_alerts"])
        self.assertTrue(cfg["offline_alerts"])
        self.assertTrue(cfg["recovery_notices"])
        self.assertEqual(cfg["remind_hours"], config.DEFAULT_REMIND_HOURS)
        self.assertEqual(cfg["check_interval_seconds"], config.DEFAULT_CHECK_INTERVAL_SECONDS)

    def test_happy_path(self):
        """A fully specified config parses into the expected values."""
        cfg = config.load_config(self._write_ini(
            "[ntfy]\nserver = https://ntfy.example.com/\ntopic = t\ntoken = tk_abc\npriority = Default\n"
            "[alerts]\nstale_minutes = 45\nbattery_low = no\noffline = off\nrecovery = false\nremind_hours = 0\n"
            "[notifier]\ncheck_interval_seconds = 30\n"
        ))
        self.assertEqual(cfg["server"], "https://ntfy.example.com")
        self.assertEqual(cfg["token"], "tk_abc")
        self.assertEqual(cfg["priority"], "default")
        self.assertEqual(cfg["stale_minutes"], 45)
        self.assertFalse(cfg["battery_alerts"])
        self.assertFalse(cfg["offline_alerts"])
        self.assertFalse(cfg["recovery_notices"])
        self.assertEqual(cfg["remind_hours"], 0)
        self.assertEqual(cfg["check_interval_seconds"], 30)

    def test_out_of_range_and_malformed_values_raise(self):
        """Below-minimum numbers, non-integers, a bad priority and a bad yes/no are all rejected."""
        for alerts_section, ntfy_extra, notifier_section in (
            ("stale_minutes = 5\n", "", ""),
            ("stale_minutes = soon\n", "", ""),
            ("remind_hours = -1\n", "", ""),
            ("battery_low = maybe\n", "", ""),
            ("", "priority = loud\n", ""),
            ("", "", "check_interval_seconds = 1\n"),
        ):
            contents = f"[ntfy]\ntopic = t\n{ntfy_extra}[alerts]\n{alerts_section}[notifier]\n{notifier_section}"
            with self.assertRaises(config.ConfigError, msg=contents):
                config.load_config(self._write_ini(contents))


    def test_nws_off_without_section(self):
        """A config with no [nws] section (written before it existed) has NWS alerts off."""
        cfg = config.load_config(self._write_ini(MINIMAL))
        self.assertFalse(cfg["nws_alerts"])
        self.assertIsNone(cfg["nws_latitude"])
        self.assertEqual(cfg["nws_check_minutes"], config.DEFAULT_NWS_CHECK_MINUTES)
        self.assertTrue(cfg["nws_ended_notices"])

    def test_nws_enabled_reads_position_and_options(self):
        """An enabled [nws] section gives the position, interval and ended-notice switch."""
        cfg = config.load_config(self._write_ini(
            MINIMAL + "[nws]\nenabled = yes\nlatitude = 47.6\nlongitude = -122.3\ncheck_minutes = 10\nended = no\n"))
        self.assertTrue(cfg["nws_alerts"])
        self.assertEqual((cfg["nws_latitude"], cfg["nws_longitude"]), (47.6, -122.3))
        self.assertEqual(cfg["nws_check_minutes"], 10)
        self.assertFalse(cfg["nws_ended_notices"])

    def test_nws_enabled_needs_valid_position_and_interval(self):
        """Enabled with a missing, non-numeric or out-of-range coordinate, or too short an interval, is an error."""
        for body in ("enabled = yes\nlongitude = 1\n",
                     "enabled = yes\nlatitude = north\nlongitude = 1\n",
                     "enabled = yes\nlatitude = 91\nlongitude = 1\n",
                     "enabled = yes\nlatitude = 1\nlongitude = -181\n",
                     "enabled = yes\nlatitude = 1\nlongitude = 1\ncheck_minutes = 1\n"):
            with self.subTest(body=body), self.assertRaises(config.ConfigError):
                config.load_config(self._write_ini(MINIMAL + "[nws]\n" + body))

    def test_nws_disabled_ignores_blank_position(self):
        """enabled = no needs no position — the template's blank latitude/longitude are fine."""
        cfg = config.load_config(self._write_ini(MINIMAL + "[nws]\nenabled = no\nlatitude =\nlongitude =\n"))
        self.assertFalse(cfg["nws_alerts"])

class ConfigPathTests(unittest.TestCase):
    """Unit tests for config.config_path()."""

    def test_env_var_overrides_default(self):
        """SENSECAP_NOTIFIER_CONFIG takes priority over the default path."""
        with mock.patch.dict(os.environ, {"SENSECAP_NOTIFIER_CONFIG": "/custom.ini"}):
            self.assertEqual(config.config_path(), "/custom.ini")

    def test_default_when_unset(self):
        """With no override, config_path() returns DEFAULT_CONFIG_PATH."""
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.config_path(), config.DEFAULT_CONFIG_PATH)


if __name__ == "__main__":
    unittest.main()
