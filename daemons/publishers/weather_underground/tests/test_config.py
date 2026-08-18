import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import config


class LoadConfigTests(unittest.TestCase):
    def _write_ini(self, contents):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "wu_publisher.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def test_missing_file_raises(self):
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/wu_publisher.ini")

    def test_missing_weather_underground_section_raises(self):
        path = self._write_ini("[publisher]\ncheck_interval_seconds = 60\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[weather_underground]", str(ctx.exception))

    def test_missing_publisher_section_raises(self):
        path = self._write_ini("[weather_underground]\nstation_id = x\nstation_key = y\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[publisher]", str(ctx.exception))

    def test_missing_station_key_raises(self):
        path = self._write_ini("[weather_underground]\nstation_id = x\n[publisher]\n")
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_non_integer_interval_raises(self):
        path = self._write_ini(
            "[weather_underground]\nstation_id = x\nstation_key = y\n"
            "[publisher]\ncheck_interval_seconds = notanumber\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_interval_below_minimum_raises(self):
        path = self._write_ini(
            "[weather_underground]\nstation_id = x\nstation_key = y\n"
            "[publisher]\ncheck_interval_seconds = 1\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_interval_defaults_when_unset(self):
        path = self._write_ini("[weather_underground]\nstation_id = x\nstation_key = y\n[publisher]\n")
        cfg = config.load_config(path)
        self.assertEqual(cfg["check_interval_seconds"], config.DEFAULT_CHECK_INTERVAL_SECONDS)

    def test_happy_path(self):
        path = self._write_ini(
            "[weather_underground]\nstation_id = KMYSTATION1\nstation_key = secret\n"
            "host = https://example.com/upload\n"
            "[publisher]\ncheck_interval_seconds = 90\n"
        )
        cfg = config.load_config(path)
        self.assertEqual(cfg["station_id"], "KMYSTATION1")
        self.assertEqual(cfg["station_key"], "secret")
        self.assertEqual(cfg["host"], "https://example.com/upload")
        self.assertEqual(cfg["check_interval_seconds"], 90)

    def test_host_defaults_when_unset(self):
        path = self._write_ini("[weather_underground]\nstation_id = x\nstation_key = y\n[publisher]\n")
        cfg = config.load_config(path)
        self.assertEqual(cfg["host"], config.DEFAULT_HOST)


class ConfigPathTests(unittest.TestCase):
    def test_env_var_overrides_default(self):
        with mock.patch.dict(os.environ, {"SENSECAP_WU_PUBLISHER_CONFIG": "/custom.ini"}):
            self.assertEqual(config.config_path(), "/custom.ini")

    def test_default_when_unset(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.config_path(), config.DEFAULT_CONFIG_PATH)


if __name__ == "__main__":
    unittest.main()
