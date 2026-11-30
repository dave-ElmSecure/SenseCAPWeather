"""Tests for daemons/publishers/openweathermap/src/config.py.

Covers load_config()'s missing-file/section/api_key validation, the
station_id-or-position rule, numeric range checks, defaults, and
config_path()'s environment-variable override.
"""
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import config


class LoadConfigTests(unittest.TestCase):
    """Unit tests for config.load_config()."""

    def _write_ini(self, owm_lines, publisher_lines=""):
        """Write an owm_publisher.ini with the given section bodies and return its path."""
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "owm_publisher.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"[openweathermap]\n{owm_lines}[publisher]\n{publisher_lines}")
        return path

    def test_missing_file_raises(self):
        """A path with no file must raise ConfigError."""
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/owm_publisher.ini")

    def test_missing_section_raises(self):
        """Both [openweathermap] and [publisher] are required."""
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "x.ini")
        with open(path, "w") as f:
            f.write("[openweathermap]\napi_key = k\nstation_id = s\n")
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_missing_or_placeholder_api_key_raises(self):
        """A blank api_key or the YOUR_API_KEY placeholder is rejected."""
        for key in ("", "YOUR_API_KEY"):
            with self.assertRaises(config.ConfigError):
                config.load_config(self._write_ini(f"api_key = {key}\nstation_id = s\n"))

    def test_needs_station_id_or_position(self):
        """Without station_id, latitude and longitude are required to register one."""
        with self.assertRaises(config.ConfigError):
            config.load_config(self._write_ini("api_key = k\nlatitude = 47\n"))
        cfg = config.load_config(self._write_ini("api_key = k\nlatitude = 47.6\nlongitude = -122.3\n"))
        self.assertIsNone(cfg["station_id"])
        self.assertEqual((cfg["latitude"], cfg["longitude"], cfg["altitude"]), (47.6, -122.3, 0.0))

    def test_station_id_alone_is_enough(self):
        """A station_id with no position is valid, and every default applies."""
        cfg = config.load_config(self._write_ini("api_key = k\nstation_id = 583436dd\n"))
        self.assertEqual(cfg["station_id"], "583436dd")
        self.assertEqual(cfg["host"], config.DEFAULT_HOST)
        self.assertEqual(cfg["external_id"], config.DEFAULT_EXTERNAL_ID)
        self.assertEqual(cfg["station_name"], config.DEFAULT_STATION_NAME)
        self.assertEqual(cfg["check_interval_seconds"], config.DEFAULT_CHECK_INTERVAL_SECONDS)
        self.assertEqual(cfg["upload_interval_seconds"], config.DEFAULT_UPLOAD_INTERVAL_SECONDS)

    def test_out_of_range_values_raise(self):
        """Out-of-range positions, a non-number, and too-short intervals are rejected."""
        for owm, publisher in (
            ("latitude = 91\nlongitude = 0\n", ""),
            ("latitude = 0\nlongitude = 181\n", ""),
            ("latitude = north\nlongitude = 0\n", ""),
            ("station_id = s\n", "check_interval_seconds = 1\n"),
            ("station_id = s\n", "upload_interval_seconds = 10\n"),
        ):
            with self.assertRaises(config.ConfigError, msg=owm + publisher):
                config.load_config(self._write_ini("api_key = k\n" + owm, publisher))

    def test_host_trailing_slash_is_stripped(self):
        """A host with a trailing slash still yields clean /stations and /measurements URLs."""
        cfg = config.load_config(self._write_ini("api_key = k\nstation_id = s\nhost = https://example.com/api/\n"))
        self.assertEqual(cfg["host"], "https://example.com/api")


class ConfigPathTests(unittest.TestCase):
    """Unit tests for config.config_path()."""

    def test_env_var_overrides_default(self):
        """SENSECAP_OWM_PUBLISHER_CONFIG takes priority over the default path."""
        with mock.patch.dict(os.environ, {"SENSECAP_OWM_PUBLISHER_CONFIG": "/custom.ini"}):
            self.assertEqual(config.config_path(), "/custom.ini")

    def test_default_when_unset(self):
        """With no override, config_path() returns DEFAULT_CONFIG_PATH."""
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.config_path(), config.DEFAULT_CONFIG_PATH)


if __name__ == "__main__":
    unittest.main()
