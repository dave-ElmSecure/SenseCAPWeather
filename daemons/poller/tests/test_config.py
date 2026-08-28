"""Tests for daemons/poller/src/config.py.

Covers load_config()'s missing-file/unparseable-file/missing-section/
missing-key/blank-key validation, the minimum poll-interval enforcement (below/at the
boundary), the happy path's returned keys and host-default/
trailing-slash handling, and config_path()'s environment-variable
override.
"""
import os
import tempfile
import unittest

import testutil  # noqa: F401

import config


class LoadConfigTests(unittest.TestCase):
    """Unit tests for config.load_config()."""

    def _write_ini(self, contents):
        """Write `contents` to a fresh temporary poller.ini file and return its path."""
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "poller.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def test_missing_file_raises_config_error(self):
        """A path with no file at all must raise ConfigError."""
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/poller.ini")

    def test_missing_sensecap_section_raises(self):
        """A config file with no [sensecap] section must raise ConfigError naming the missing section."""
        path = self._write_ini("[poller]\npoll_interval_seconds = 360\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[sensecap]", str(ctx.exception))

    def test_missing_poller_section_raises(self):
        """A config file with no [poller] section must raise ConfigError naming the missing section."""
        path = self._write_ini("[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[poller]", str(ctx.exception))

    def test_missing_required_sensecap_key_raises(self):
        """A [sensecap] section missing a required key (here api_key/device_eui) must raise ConfigError."""
        path = self._write_ini(
            "[sensecap]\napi_id = x\n[poller]\npoll_interval_seconds = 360\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_blank_required_sensecap_key_raises(self):
        """A required credential key that is present but blank must raise ConfigError naming that key, rather than starting a daemon that fails every poll."""
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui =\n"
            "[poller]\npoll_interval_seconds = 360\n"
        )
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("device_eui", str(ctx.exception))

    def test_unparseable_file_raises_config_error(self):
        """A syntactically broken config file must surface as ConfigError, not configparser's own exception type."""
        path = self._write_ini("this is not an ini file at all\n")
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_non_integer_interval_raises(self):
        """A non-integer poll_interval_seconds value must raise ConfigError."""
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n"
            "[poller]\npoll_interval_seconds = notanumber\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_interval_below_minimum_raises(self):
        """A poll_interval_seconds below MIN_POLL_INTERVAL_SECONDS must raise ConfigError mentioning the minimum."""
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n"
            "[poller]\npoll_interval_seconds = 60\n"
        )
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("minimum", str(ctx.exception))

    def test_interval_at_minimum_is_accepted(self):
        """A poll_interval_seconds exactly equal to MIN_POLL_INTERVAL_SECONDS must be accepted (the boundary is inclusive)."""
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n"
            f"[poller]\npoll_interval_seconds = {config.MIN_POLL_INTERVAL_SECONDS}\n"
        )
        cfg = config.load_config(path)
        self.assertEqual(cfg["poll_interval_seconds"], config.MIN_POLL_INTERVAL_SECONDS)

    def test_happy_path_returns_all_expected_keys(self):
        """A complete, valid config file must parse into the expected dict, with a configured host's trailing slash stripped."""
        path = self._write_ini(
            "[sensecap]\napi_id = myid\napi_key = mykey\ndevice_eui = EUI\n"
            "host = https://example.com/api/\n"
            "[poller]\npoll_interval_seconds = 400\n"
        )
        cfg = config.load_config(path)
        self.assertEqual(cfg["api_id"], "myid")
        self.assertEqual(cfg["api_key"], "mykey")
        self.assertEqual(cfg["device_eui"], "EUI")
        self.assertEqual(cfg["host"], "https://example.com/api")  # trailing slash stripped
        self.assertEqual(cfg["poll_interval_seconds"], 400)

    def test_host_defaults_when_unset(self):
        """With no `host` key, the returned config's `host` must default to config.DEFAULT_HOST."""
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n"
            "[poller]\npoll_interval_seconds = 400\n"
        )
        cfg = config.load_config(path)
        self.assertEqual(cfg["host"], config.DEFAULT_HOST)


class ConfigPathTests(unittest.TestCase):
    """Unit tests for config.config_path()."""

    def test_env_var_overrides_default(self):
        """A set SENSECAP_POLLER_CONFIG environment variable must take priority over the default path."""
        import unittest.mock as mock

        with mock.patch.dict(os.environ, {"SENSECAP_POLLER_CONFIG": "/custom/path.ini"}):
            self.assertEqual(config.config_path(), "/custom/path.ini")

    def test_default_when_env_unset(self):
        """With no SENSECAP_POLLER_CONFIG environment variable, config_path() must return DEFAULT_CONFIG_PATH."""
        import unittest.mock as mock

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.config_path(), config.DEFAULT_CONFIG_PATH)


if __name__ == "__main__":
    unittest.main()
