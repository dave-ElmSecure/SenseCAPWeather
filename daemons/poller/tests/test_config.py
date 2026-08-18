import os
import tempfile
import unittest

import testutil  # noqa: F401

import config


class LoadConfigTests(unittest.TestCase):
    def _write_ini(self, contents):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = os.path.join(tmpdir.name, "poller.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(contents)
        return path

    def test_missing_file_raises_config_error(self):
        with self.assertRaises(config.ConfigError):
            config.load_config("/nonexistent/poller.ini")

    def test_missing_sensecap_section_raises(self):
        path = self._write_ini("[poller]\npoll_interval_seconds = 360\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[sensecap]", str(ctx.exception))

    def test_missing_poller_section_raises(self):
        path = self._write_ini("[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n")
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("[poller]", str(ctx.exception))

    def test_missing_required_sensecap_key_raises(self):
        path = self._write_ini(
            "[sensecap]\napi_id = x\n[poller]\npoll_interval_seconds = 360\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_non_integer_interval_raises(self):
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n"
            "[poller]\npoll_interval_seconds = notanumber\n"
        )
        with self.assertRaises(config.ConfigError):
            config.load_config(path)

    def test_interval_below_minimum_raises(self):
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n"
            "[poller]\npoll_interval_seconds = 60\n"
        )
        with self.assertRaises(config.ConfigError) as ctx:
            config.load_config(path)
        self.assertIn("minimum", str(ctx.exception))

    def test_interval_at_minimum_is_accepted(self):
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n"
            f"[poller]\npoll_interval_seconds = {config.MIN_POLL_INTERVAL_SECONDS}\n"
        )
        cfg = config.load_config(path)
        self.assertEqual(cfg["poll_interval_seconds"], config.MIN_POLL_INTERVAL_SECONDS)

    def test_happy_path_returns_all_expected_keys(self):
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
        path = self._write_ini(
            "[sensecap]\napi_id = x\napi_key = y\ndevice_eui = z\n"
            "[poller]\npoll_interval_seconds = 400\n"
        )
        cfg = config.load_config(path)
        self.assertEqual(cfg["host"], config.DEFAULT_HOST)


class ConfigPathTests(unittest.TestCase):
    def test_env_var_overrides_default(self):
        import unittest.mock as mock

        with mock.patch.dict(os.environ, {"SENSECAP_POLLER_CONFIG": "/custom/path.ini"}):
            self.assertEqual(config.config_path(), "/custom/path.ini")

    def test_default_when_env_unset(self):
        import unittest.mock as mock

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.config_path(), config.DEFAULT_CONFIG_PATH)


if __name__ == "__main__":
    unittest.main()
