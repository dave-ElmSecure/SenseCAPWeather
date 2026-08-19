"""Tests for apache/cgi-bin/_cache.py.

Covers the on-disk cache's read/write round trip, staleness expiry, the
freshness_ms=None "don't cache" case, cache-key isolation between different
query params, None-valued params being excluded from the cache key, and
graceful degradation on a corrupt cache file or an unwritable cache
directory.
"""
import tempfile
import time
import unittest
from unittest import mock

import testutil  # noqa: F401

import _cache as cache


class CacheTests(unittest.TestCase):
    """Unit tests for _cache.read()/write(), backed by a temporary directory."""

    def setUp(self):
        """Redirect `cache.CACHE_DIR` to a fresh temporary directory for the duration of each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        patcher = mock.patch.object(cache, "CACHE_DIR", self._tmpdir.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_miss_when_nothing_written(self):
        """Reading a key that was never written must return None."""
        self.assertIsNone(cache.read("endpoint", {"a": "1"}))

    def test_write_then_read_round_trips(self):
        """A freshly-written entry must be readable back with the same status and body."""
        now_ms = round(time.time() * 1000)
        cache.write("endpoint", {"a": "1"}, 200, b'{"x": 1}', now_ms, max_age_ms=60_000)
        status, body = cache.read("endpoint", {"a": "1"})
        self.assertEqual(status, 200)
        self.assertEqual(body, b'{"x": 1}')

    def test_stale_entry_is_a_miss(self):
        """An entry whose freshness_ms is older than max_age_ms must read back as a miss (None)."""
        stale_freshness_ms = round(time.time() * 1000) - 120_000
        cache.write("endpoint", {"a": "1"}, 200, b"body", stale_freshness_ms, max_age_ms=60_000)
        self.assertIsNone(cache.read("endpoint", {"a": "1"}))

    def test_freshness_none_skips_writing(self):
        """A None freshness_ms must skip the write entirely, leaving the key unreadable."""
        cache.write("endpoint", {"a": "1"}, 200, b"body", None, max_age_ms=60_000)
        self.assertIsNone(cache.read("endpoint", {"a": "1"}))

    def test_different_query_params_are_different_cache_entries(self):
        """Two writes with different query param values must not collide — each must read back its own body."""
        now_ms = round(time.time() * 1000)
        cache.write("endpoint", {"a": "1"}, 200, b"one", now_ms, max_age_ms=60_000)
        cache.write("endpoint", {"a": "2"}, 200, b"two", now_ms, max_age_ms=60_000)
        self.assertEqual(cache.read("endpoint", {"a": "1"})[1], b"one")
        self.assertEqual(cache.read("endpoint", {"a": "2"})[1], b"two")

    def test_none_valued_params_are_ignored_in_the_cache_key(self):
        """A None-valued query param must not affect the cache key — writing with it present must still be readable without it."""
        now_ms = round(time.time() * 1000)
        cache.write("endpoint", {"a": "1", "b": None}, 200, b"body", now_ms, max_age_ms=60_000)
        status, body = cache.read("endpoint", {"a": "1"})
        self.assertEqual(body, b"body")

    def test_corrupt_cache_file_is_treated_as_a_miss(self):
        """A cache file containing invalid JSON must read back as a miss (None) rather than raising."""
        now_ms = round(time.time() * 1000)
        cache.write("endpoint", {"a": "1"}, 200, b"body", now_ms, max_age_ms=60_000)
        path = cache._cache_path("endpoint", {"a": "1"})
        with open(path, "w", encoding="utf-8") as f:
            f.write("not valid json{{{")
        self.assertIsNone(cache.read("endpoint", {"a": "1"}))

    def test_write_failure_does_not_raise(self):
        """A CACHE_DIR that can't be created must degrade silently rather than raise, since caching is a pure optimization."""
        # A CACHE_DIR that can't be created (nested under a file, not a dir)
        # should degrade silently rather than blow up the request.
        bogus_dir = f"{self._tmpdir.name}/not-a-dir-because-this-is-a-file/nested"
        with open(f"{self._tmpdir.name}/not-a-dir-because-this-is-a-file", "w") as f:
            f.write("x")
        with mock.patch.object(cache, "CACHE_DIR", bogus_dir):
            cache.write("endpoint", {"a": "1"}, 200, b"body", round(time.time() * 1000), 1000)  # should not raise


if __name__ == "__main__":
    unittest.main()
