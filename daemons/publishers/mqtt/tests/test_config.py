"""Tests for daemons/publishers/mqtt/src/config.py.

Covers load_config()'s missing-file/missing-section validation, its
defaults, the TLS default port, the port/interval/expiry/topic-prefix
range checks, the password-without-user-name rule, and config_path()'s
environment-variable override.
"""
import os
import tempfile
import unittest
from unittest import mock

import testutil  # noqa: F401

import config

#: The three sections, empty, so every option falls back to its default.
MINIMAL_INI = "[mqtt]\n[home_assistant]\n[publisher]\n"


class LoadConfigTests(unittest.TestCase):
    """Unit tests for config.load_config()."""

    def _write_ini(self, contents):
        """Writes `contents` to a fresh temporary mqtt_publisher.ini and returns its path."""
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "mqtt_publisher.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def _load_with(self, section, line):
        """Loads MINIMAL_INI with `line` added under [`section`]."""
        contents = MINIMAL_INI.replace(f"[{section}]\n", f"[{section}]\n{line}\n")
        return config.load_config(self._write_ini(contents))

    def test_missing_file_raises(self):
        """A path with no file must raise ConfigError."""
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/mqtt_publisher.ini")

    def test_missing_section_raises_naming_it(self):
        """Each of the three sections is required."""
        for section in ("mqtt", "home_assistant", "publisher"):
            with self.subTest(section=section):
                path = self._write_ini(MINIMAL_INI.replace(f"[{section}]\n", ""))
                with self.assertRaises(config.ConfigError) as ctx:
                    config.load_config(path)
                self.assertIn(f"[{section}]", str(ctx.exception))

    def test_defaults(self):
        """Empty sections must give every documented default."""
        cfg = config.load_config(self._write_ini(MINIMAL_INI))
        self.assertEqual(cfg, {
            "host": "localhost", "port": 1883, "tls": False, "username": "", "password": "",
            "client_id": "sensecap-mqtt-publisher", "discovery_prefix": "homeassistant",
            "topic_prefix": "sensecap", "device_name": "SenseCAP Weather Station",
            "check_interval_seconds": 60, "expire_after_seconds": 1800,
        })

    def test_tls_changes_default_port(self):
        """With tls on and no port, the port must default to 8883."""
        cfg = self._load_with("mqtt", "tls = true")
        self.assertTrue(cfg["tls"])
        self.assertEqual(cfg["port"], 8883)

    def test_bad_tls_value_raises(self):
        """A tls value that isn't a boolean must be rejected."""
        with self.assertRaises(config.ConfigError):
            self._load_with("mqtt", "tls = maybe")

    def test_password_with_percent_sign_is_read_literally(self):
        """Passwords may contain % (interpolation is off)."""
        cfg = config.load_config(self._write_ini(
            "[mqtt]\nusername = u\npassword = 50%off\n[home_assistant]\n[publisher]\n"))
        self.assertEqual(cfg["password"], "50%off")

    def test_password_without_username_raises(self):
        """MQTT can't send a password alone, so the config must say so up front."""
        with self.assertRaises(config.ConfigError):
            self._load_with("mqtt", "password = secret")

    def test_port_range(self):
        """Ports outside 1-65535, or non-numeric, must be rejected."""
        for value in ("0", "65536", "abc"):
            with self.subTest(port=value), self.assertRaises(config.ConfigError):
                self._load_with("mqtt", f"port = {value}")

    def test_check_interval_minimum(self):
        """A check interval below the minimum must be rejected."""
        with self.assertRaises(config.ConfigError):
            self._load_with("publisher", f"check_interval_seconds = {config.MIN_CHECK_INTERVAL_SECONDS - 1}")

    def test_expire_after_zero_or_at_least_minimum(self):
        """expire_after_seconds may be 0 or >= the minimum, nothing in between."""
        self.assertEqual(self._load_with("home_assistant", "expire_after_seconds = 0")["expire_after_seconds"], 0)
        with self.assertRaises(config.ConfigError):
            self._load_with("home_assistant", "expire_after_seconds = 60")

    def test_topic_prefix_validation(self):
        """Wildcards, spaces, empty levels and leading '/' or '$' must be rejected; a trailing '/' is trimmed."""
        for value in ("a/+", "a/#", "a b", "a//b", "/a", "$SYS"):
            with self.subTest(prefix=value), self.assertRaises(config.ConfigError):
                self._load_with("home_assistant", f"topic_prefix = {value}")
        self.assertEqual(self._load_with("home_assistant", "topic_prefix = home/weather/")["topic_prefix"],
                         "home/weather")


class ConfigPathTests(unittest.TestCase):
    """Unit tests for config.config_path()."""

    def test_environment_override(self):
        """SENSECAP_MQTT_PUBLISHER_CONFIG must override the default path."""
        with mock.patch.dict(os.environ, {"SENSECAP_MQTT_PUBLISHER_CONFIG": "/tmp/x.ini"}):
            self.assertEqual(config.config_path(), "/tmp/x.ini")

    def test_default(self):
        """Without the override, the installed default path is used."""
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.config_path(), config.DEFAULT_CONFIG_PATH)


if __name__ == "__main__":
    unittest.main()
