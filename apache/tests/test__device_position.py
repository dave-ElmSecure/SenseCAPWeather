"""Tests for apache/cgi-bin/_device_position.py.

Covers _get_device_record()'s cache hit/miss/error paths,
get_device_position()'s latitude/longitude extraction and error cases,
get_device_name()'s presence/absence handling, and _fetch_raw()'s HTTP
request shape and timeout handling.
"""
import unittest
from unittest import mock

import testutil  # noqa: F401

import _device_position as device_position
from _common import ApiError


class GetDeviceRecordTests(unittest.TestCase):
    """Unit tests for _device_position._get_device_record()."""

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_cache_hit_skips_network_fetch(self):
        """A fresh cache entry must be used directly, without calling `_fetch_raw`."""
        body = b'{"code": "0", "data": [{"position": {"latitude": 1.0, "longitude": 2.0}}]}'
        with mock.patch.object(device_position.cache, "read", return_value=(200, body)), \
             mock.patch.object(device_position, "_fetch_raw") as fetch_raw:
            record = device_position._get_device_record("EUI", self._config())
        fetch_raw.assert_not_called()
        self.assertEqual(record["position"]["latitude"], 1.0)

    def test_cache_miss_fetches_and_writes(self):
        """A cache miss must trigger a live fetch and write the result back to the cache."""
        body = b'{"code": "0", "data": [{"position": {"latitude": 1.0, "longitude": 2.0}}]}'
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(200, body)), \
             mock.patch.object(device_position.cache, "write") as cache_write:
            device_position._get_device_record("EUI", self._config())
        cache_write.assert_called_once()

    def test_non_200_status_raises_api_error(self):
        """A non-200 HTTP status from the live fetch must raise ApiError with that same status."""
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(502, b"{}")):
            with self.assertRaises(ApiError) as ctx:
                device_position._get_device_record("EUI", self._config())
        self.assertEqual(ctx.exception.status, 502)

    def test_sensecap_error_code_raises_api_error(self):
        """A SenseCAP application-level error (`code` != "0") must raise ApiError carrying SenseCAP's own message."""
        body = b'{"code": "1", "msg": "bad device"}'
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(200, body)):
            with self.assertRaises(ApiError) as ctx:
                device_position._get_device_record("EUI", self._config())
        self.assertEqual(ctx.exception.message, "bad device")

    def test_empty_devices_list_raises_api_error(self):
        """An empty `data` array (SenseCAP knows nothing about this device) must raise ApiError."""
        body = b'{"code": "0", "data": []}'
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(200, body)):
            with self.assertRaises(ApiError):
                device_position._get_device_record("EUI", self._config())


    def test_sensecap_error_code_is_not_cached(self):
        """An HTTP 200 carrying a SenseCAP application-level error must not be written to the cache — doing so pinned the failure for the full 24-hour CACHE_MS."""
        body = b'{"code": "1", "msg": "bad device"}'
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(200, body)), \
             mock.patch.object(device_position.cache, "write") as cache_write:
            with self.assertRaises(ApiError):
                device_position._get_device_record("EUI", self._config())
        cache_write.assert_not_called()

    def test_empty_devices_list_is_not_cached(self):
        """An HTTP 200 with no device record must not be written to the cache either, for the same reason."""
        body = b'{"code": "0", "data": []}'
        with mock.patch.object(device_position.cache, "read", return_value=None), \
             mock.patch.object(device_position, "_fetch_raw", return_value=(200, body)), \
             mock.patch.object(device_position.cache, "write") as cache_write:
            with self.assertRaises(ApiError):
                device_position._get_device_record("EUI", self._config())
        cache_write.assert_not_called()

    def test_cached_error_body_still_raises_rather_than_being_returned(self):
        """A pre-existing cache entry holding an error body (written by an older build) must still be rejected, not handed back as a record."""
        body = b'{"code": "1", "msg": "bad device"}'
        with mock.patch.object(device_position.cache, "read", return_value=(200, body)):
            with self.assertRaises(ApiError) as ctx:
                device_position._get_device_record("EUI", self._config())
        self.assertEqual(ctx.exception.message, "bad device")


class GetDevicePositionTests(unittest.TestCase):
    """Unit tests for _device_position.get_device_position()."""

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_returns_latitude_and_longitude(self):
        """A record with a full position must return its (latitude, longitude) as a tuple."""
        record = {"position": {"latitude": 12.5, "longitude": -3.5}}
        with mock.patch.object(device_position, "_get_device_record", return_value=record):
            lat, lon = device_position.get_device_position("EUI", self._config())
        self.assertEqual((lat, lon), (12.5, -3.5))

    def test_missing_position_raises_api_error(self):
        """An empty `position` dict must raise ApiError with status 502 (no position on file)."""
        record = {"position": {}}
        with mock.patch.object(device_position, "_get_device_record", return_value=record):
            with self.assertRaises(ApiError) as ctx:
                device_position.get_device_position("EUI", self._config())
        self.assertEqual(ctx.exception.status, 502)

    def test_no_position_key_at_all_raises_api_error(self):
        """A record with no `position` key at all must also raise ApiError."""
        with mock.patch.object(device_position, "_get_device_record", return_value={}):
            with self.assertRaises(ApiError):
                device_position.get_device_position("EUI", self._config())


class GetDeviceNameTests(unittest.TestCase):
    """Unit tests for _device_position.get_device_name()."""

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_returns_name_when_present(self):
        """A record with a `device_name` must return that name."""
        with mock.patch.object(device_position, "_get_device_record", return_value={"device_name": "Backyard"}):
            self.assertEqual(device_position.get_device_name("EUI", self._config()), "Backyard")

    def test_returns_none_when_absent(self):
        """A record with no `device_name` key must return None (not an error)."""
        with mock.patch.object(device_position, "_get_device_record", return_value={}):
            self.assertIsNone(device_position.get_device_name("EUI", self._config()))

    def test_returns_none_when_blank(self):
        """A record with an empty-string `device_name` must return None, treated the same as absent."""
        with mock.patch.object(device_position, "_get_device_record", return_value={"device_name": ""}):
            self.assertIsNone(device_position.get_device_name("EUI", self._config()))


class FetchRawTests(unittest.TestCase):
    """Unit tests for _device_position._fetch_raw()."""

    def _config(self):
        """Return a fresh copy of the shared fake config for use by each test."""
        return dict(testutil.FAKE_CONFIG)

    def test_posts_json_body_with_device_euis(self):
        """The live request must be a POST with a JSON body containing the device EUI and a JSON content type."""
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
        """A request timeout must raise ApiError with status 504."""
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(ApiError) as ctx:
                device_position._fetch_raw("EUI", self._config())
        self.assertEqual(ctx.exception.status, 504)


if __name__ == "__main__":
    unittest.main()
