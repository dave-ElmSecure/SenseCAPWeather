"""Tests for daemons/publishers/weathercloud/src/config.py.

Covers load_config()'s missing-file/missing-section/missing-key
validation, the check-interval minimum/default handling, the happy
path's returned keys, and config_path()'s environment-variable
override.
"""
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import config


class LoadConfigTests(unittest.TestCase):
    """Unit tests for config.load_config()."""

    def _write_ini(self, contents):
        """Write `contents` to a fresh temporary weathercloud_publisher.ini file and return its path."""
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "weathercloud_publisher.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def test_missing_file_raises(self):
        """A path with no file at all must raise ConfigError."""
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/weathercloud_publisher.ini")

    def test_missing_weathercloud_section_raises(self):
        """A config file with no [weathercloud] section must raise ConfigError naming the missing section."""
        path = self._write_ini("[publisher]\ncheck_interval_seconds = 60\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[weathercloud]", str(ctx.exception))

    def test_missing_publisher_section_raises(self):
        """A config file with no [publisher] section must raise ConfigError naming the missing section."""
        path = self._write_ini("[weathercloud]\nweathercloud_id = x\nweathercloud_key = y\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[publisher]", str(ctx.exception))

    def test_missing_key_raises(self):
        """A [weathercloud] section missing weathercloud_key must raise ConfigError."""
        path = self._write_ini("[weathercloud]\nweathercloud_id = x\n[publisher]\n")
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_non_integer_interval_raises(self):
        """A non-integer check_interval_seconds value must raise ConfigError."""
        path = self._write_ini(
            "[weathercloud]\nweathercloud_id = x\nweathercloud_key = y\n"
            "[publisher]\ncheck_interval_seconds = notanumber\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_interval_below_minimum_raises(self):
        """A check_interval_seconds below MIN_CHECK_INTERVAL_SECONDS must raise ConfigError."""
        path = self._write_ini(
            "[weathercloud]\nweathercloud_id = x\nweathercloud_key = y\n"
            "[publisher]\ncheck_interval_seconds = 1\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_interval_defaults_when_unset(self):
        """With no check_interval_seconds key, the returned config must use DEFAULT_CHECK_INTERVAL_SECONDS."""
        path = self._write_ini("[weathercloud]\nweathercloud_id = x\nweathercloud_key = y\n[publisher]\n")
        cfg = config.load_config(path)
        self.assertEqual(cfg["check_interval_seconds"], config.DEFAULT_CHECK_INTERVAL_SECONDS)
        self.assertEqual(cfg["upload_interval_seconds"], config.DEFAULT_UPLOAD_INTERVAL_SECONDS)

    def test_upload_interval_below_minimum_raises(self):
        """An upload_interval_seconds below MIN_UPLOAD_INTERVAL_SECONDS must raise ConfigError."""
        path = self._write_ini(
            "[weathercloud]\nweathercloud_id = x\nweathercloud_key = y\n"
            "[publisher]\nupload_interval_seconds = 30\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_happy_path(self):
        """A complete, valid config file must parse into the expected dict of settings."""
        path = self._write_ini(
            "[weathercloud]\nweathercloud_id = KMYSTATION1\nweathercloud_key = secret\n"
            "host = https://example.com/upload\n"
            "[publisher]\ncheck_interval_seconds = 90\nupload_interval_seconds = 60\n"
        )
        cfg = config.load_config(path)
        self.assertEqual(cfg["weathercloud_id"], "KMYSTATION1")
        self.assertEqual(cfg["weathercloud_key"], "secret")
        self.assertEqual(cfg["upload_interval_seconds"], 60)
        self.assertEqual(cfg["host"], "https://example.com/upload")
        self.assertEqual(cfg["check_interval_seconds"], 90)

    def test_host_defaults_when_unset(self):
        """With no `host` key, the returned config's `host` must default to config.DEFAULT_HOST."""
        path = self._write_ini("[weathercloud]\nweathercloud_id = x\nweathercloud_key = y\n[publisher]\n")
        cfg = config.load_config(path)
        self.assertEqual(cfg["host"], config.DEFAULT_HOST)


class ConfigPathTests(unittest.TestCase):
    """Unit tests for config.config_path()."""

    def test_env_var_overrides_default(self):
        """A set SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG environment variable must take priority over the default path."""
        with mock.patch.dict(os.environ, {"SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG": "/custom.ini"}):
            self.assertEqual(config.config_path(), "/custom.ini")

    def test_default_when_unset(self):
        """With no SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG environment variable, config_path() must return DEFAULT_CONFIG_PATH."""
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.config_path(), config.DEFAULT_CONFIG_PATH)


if __name__ == "__main__":
    unittest.main()
