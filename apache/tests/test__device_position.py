import unittest
from unittest import mock

import testutil  # noqa: F401

import _device_position as device_position
from _common import ApiError


class GetDeviceRecordTests(unittest.TestCase):
    def _config(self):
        return dict(testutil.FAKE_CONFIG)

    def test_cache_hit_skips_network_fetch(self):
        body = b'{"code": "0", "data": [{"position": {"latitude": 1.0, "longitude": 2.0}}]}'
        with mock.patch.object(device_position.cache, "read", return_value=(200, body)), \
             mock.patch.object(device_position, "_fetch_raw") as fetch_raw:
            record = device_position._get_device_record("EUI", self._config())
        fetch_raw.assert_not_called()
        self.assertEqual(record["position"]["latitude"], 1.0)

    def test_cache_miss_fetches_and_writes(self):
        body = b'{"code": "0", "data": [{"position": {"latitude": 1.0, "longitude": 2.0}}]}'
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(200, body)), \
             mock.patch.object(device_position.cache, "write") as cache_write:
            device_position._get_device_record("EUI", self._config())
        cache_write.assert_called_once()

    def test_non_200_status_raises_api_error(self):
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(502, b"{}")):
            with self.assertRaises(ApiError) as ctx:
                device_position._get_device_record("EUI", self._config())
        self.assertEqual(ctx.exception.status, 502)

    def test_sensecap_error_code_raises_api_error(self):
        body = b'{"code": "1", "msg": "bad device"}'
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(200, body)):
            with self.assertRaises(ApiError) as ctx:
                device_position._get_device_record("EUI", self._config())
        self.assertEqual(ctx.exception.message, "bad device")

    def test_empty_devices_list_raises_api_error(self):
        body = b'{"code": "0", "data": []}'
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(200, body)):
            with self.assertRaises(ApiError):
                device_position._get_device_record("EUI", self._config())


class GetDevicePositionTests(unittest.TestCase):
    def _config(self):
        return dict(testutil.FAKE_CONFIG)

    def test_returns_latitude_and_longitude(self):
        record = {"position": {"latitude": 12.5, "longitude": -3.5}}
        with mock.patch.object(device_position, "_get_device_record", return_value=record):
            lat, lon = device_position.get_device_position("EUI", self._config())
        self.assertEqual((lat, lon), (12.5, -3.5))

    def test_missing_position_raises_api_error(self):
        record = {"position": {}}
        with mock.patch.object(device_position, "_get_device_record", return_value=record):
            with self.assertRaises(ApiError) as ctx:
                device_position.get_device_position("EUI", self._config())
        self.assertEqual(ctx.exception.status, 502)

    def test_no_position_key_at_all_raises_api_error(self):
        with mock.patch.object(device_position, "_get_device_record", return_value={}):
            with self.assertRaises(ApiError):
                device_position.get_device_position("EUI", self._config())


class GetDeviceNameTests(unittest.TestCase):
    def _config(self):
        return dict(testutil.FAKE_CONFIG)

    def test_returns_name_when_present(self):
        with mock.patch.object(device_position, "_get_device_record", return_value={"device_name": "Backyard"}):
            self.assertEqual(device_position.get_device_name("EUI", self._config()), "Backyard")

    def test_returns_none_when_absent(self):
        with mock.patch.object(device_position, "_get_device_record", return_value={}):
            self.assertIsNone(device_position.get_device_name("EUI", self._config()))

    def test_returns_none_when_blank(self):
        with mock.patch.object(device_position, "_get_device_record", return_value={"device_name": ""}):
            self.assertIsNone(device_position.get_device_name("EUI", self._config()))


class FetchRawTests(unittest.TestCase):
    def _config(self):
        return dict(testutil.FAKE_CONFIG)

    def test_posts_json_body_with_device_euis(self):
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["method"] = request.get_method()
            captured["body"] = request.data
            captured["content_type"] = request.get_header("Content-type")
            return testutil.fake_urlopen(200, b"{}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            device_position._fetch_raw("EUI123", self._config())
        self.assertEqual(captured["method"], "POST")
        self.assertIn(b"EUI123", captured["body"])
        self.assertEqual(captured["content_type"], "application/json")

    def test_timeout_raises_504(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(ApiError) as ctx:
                device_position._fetch_raw("EUI", self._config())
        self.assertEqual(ctx.exception.status, 504)


if __name__ == "__main__":
    unittest.main()
