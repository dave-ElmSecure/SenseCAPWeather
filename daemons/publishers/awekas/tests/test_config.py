"""Tests for daemons/publishers/awekas/src/config.py.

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
        """Write `contents` to a fresh temporary awekas_publisher.ini file and return its path."""
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "awekas_publisher.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def test_missing_file_raises(self):
        """A path with no file at all must raise ConfigError."""
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/awekas_publisher.ini")

    def test_missing_awekas_section_raises(self):
        """A config file with no [awekas] section must raise ConfigError naming the missing section."""
        path = self._write_ini("[publisher]\ncheck_interval_seconds = 60\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[awekas]", str(ctx.exception))

    def test_missing_publisher_section_raises(self):
        """A config file with no [publisher] section must raise ConfigError naming the missing section."""
        path = self._write_ini("[awekas]\nusername = x\npassword = y\nlatitude = 48\nlongitude = 16\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[publisher]", str(ctx.exception))

    def test_missing_password_raises(self):
        """An [awekas] section missing password must raise ConfigError."""
        path = self._write_ini("[awekas]\nusername = x\n[publisher]\n")
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_non_integer_interval_raises(self):
        """A non-integer check_interval_seconds value must raise ConfigError."""
        path = self._write_ini(
            "[awekas]\nusername = x\npassword = y\nlatitude = 48\nlongitude = 16\n"
            "[publisher]\ncheck_interval_seconds = notanumber\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_interval_below_minimum_raises(self):
        """A check_interval_seconds below MIN_CHECK_INTERVAL_SECONDS must raise ConfigError."""
        path = self._write_ini(
            "[awekas]\nusername = x\npassword = y\nlatitude = 48\nlongitude = 16\n"
            "[publisher]\ncheck_interval_seconds = 1\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_interval_defaults_when_unset(self):
        """With no check_interval_seconds key, the returned config must use DEFAULT_CHECK_INTERVAL_SECONDS."""
        path = self._write_ini("[awekas]\nusername = x\npassword = y\nlatitude = 48\nlongitude = 16\n[publisher]\n")
        cfg = config.load_config(path)
        self.assertEqual(cfg["check_interval_seconds"], config.DEFAULT_CHECK_INTERVAL_SECONDS)
        self.assertEqual(cfg["upload_interval_seconds"], config.DEFAULT_UPLOAD_INTERVAL_SECONDS)
        self.assertEqual(cfg["language"], config.DEFAULT_LANGUAGE)

    def test_position_and_upload_interval_are_validated(self):
        """A missing/out-of-range coordinate or an upload interval under 5 minutes must raise ConfigError."""
        for awekas_extra, publisher_extra in (
            ("latitude = \nlongitude = 16\n", ""),
            ("latitude = 95\nlongitude = 16\n", ""),
            ("latitude = 48\nlongitude = east\n", ""),
            ("latitude = 48\nlongitude = 16\n", "upload_interval_seconds = 120\n"),
        ):
            path = self._write_ini(f"[awekas]\nusername = x\npassword = y\n{awekas_extra}[publisher]\n{publisher_extra}")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_happy_path(self):
        """A complete, valid config file must parse into the expected dict of settings."""
        path = self._write_ini(
            "[awekas]\nusername = me\npassword = secret\nlatitude = 48.2\nlongitude = -16.4\nlanguage = de\n"
            "host = https://example.com/upload\n"
            "[publisher]\ncheck_interval_seconds = 90\nupload_interval_seconds = 600\n"
        )
        cfg = config.load_config(path)
        self.assertEqual(cfg["username"], "me")
        self.assertEqual(cfg["password"], "secret")
        self.assertEqual((cfg["latitude"], cfg["longitude"]), (48.2, -16.4))
        self.assertEqual(cfg["language"], "de")
        self.assertEqual(cfg["upload_interval_seconds"], 600)
        self.assertEqual(cfg["host"], "https://example.com/upload")
        self.assertEqual(cfg["check_interval_seconds"], 90)

    def test_host_defaults_when_unset(self):
        """With no `host` key, the returned config's `host` must default to config.DEFAULT_HOST."""
        path = self._write_ini("[awekas]\nusername = x\npassword = y\nlatitude = 48\nlongitude = 16\n[publisher]\n")
        cfg = config.load_config(path)
        self.assertEqual(cfg["host"], config.DEFAULT_HOST)


class ConfigPathTests(unittest.TestCase):
    """Unit tests for config.config_path()."""

    def test_env_var_overrides_default(self):
        """A set SENSECAP_AWEKAS_PUBLISHER_CONFIG environment variable must take priority over the default path."""
        with mock.patch.dict(os.environ, {"SENSECAP_AWEKAS_PUBLISHER_CONFIG": "/custom.ini"}):
            self.assertEqual(config.config_path(), "/custom.ini")

    def test_default_when_unset(self):
        """With no SENSECAP_AWEKAS_PUBLISHER_CONFIG environment variable, config_path() must return DEFAULT_CONFIG_PATH."""
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.config_path(), config.DEFAULT_CONFIG_PATH)


if __name__ == "__main__":
    unittest.main()
