#!/usr/bin/env python3
"""On-disk response cache, keyed by endpoint + query params.

Each CGI invocation is a fresh process — there's no long-running app to hold
an in-memory cache — so this persists small JSON entries under apache/cache/.
Deliberately has no dependency on the other _*.py modules (SenseCAP-shape
knowledge lives in the caller); this just stores bytes against a freshness
timestamp the caller supplies.
"""
import hashlib
import json
import os
import time

# Directory the cache entries live under: <repo>/apache/cache/. Derived from
# this file's own location (two levels up from apache/cgi-bin/_cache.py)
# rather than hardcoded, so it works regardless of the CGI process's cwd.
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")

# How long an entry file is kept on disk before _sweep() deletes it,
# regardless of its own max_age_ms. This is a disk-space ceiling, not a
# correctness mechanism — read() already refuses to serve anything past
# its own freshness window, so an entry lingering here between expiring
# and being swept is never served. Deliberately far longer than the
# longest max_age_ms any caller passes (24h, for the device position/name
# lookup), so a still-useful entry is never swept out from under a live
# request. Uses file mtime rather than re-parsing every entry's JSON, so
# the sweep stays a cheap stat() per file.
SWEEP_MAX_AGE_SECONDS = 7 * 24 * 60 * 60


def _sweep(now):
    """Delete cache files that have aged past `SWEEP_MAX_AGE_SECONDS`.

    Without this, every distinct (endpoint, query) combination ever
    requested would leave a file behind forever — each new unit-preference
    combination on the dashboard, each device EUI ever queried — since
    entries are only ever overwritten in place, never removed. Also clears
    orphaned "*.tmp" files, which write() leaves behind if a CGI process
    dies between creating one and renaming it into place.

    Args:
        now: current epoch time in seconds, passed in rather than read
            here so the caller's single time.time() call covers both the
            entry it's writing and this sweep.

    Returns:
        None. Best-effort, like write() itself: any failure to list the
        directory or unlink a file is ignored rather than propagated, so a
        sweep problem can never fail the request that triggered it.
    """
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        return
    for name in names:
        if not (name.endswith(".json") or name.endswith(".tmp")):
            continue
        path = os.path.join(CACHE_DIR, name)
        try:
            if now - os.path.getmtime(path) > SWEEP_MAX_AGE_SECONDS:
                os.remove(path)
        except OSError:
            # Already gone (a concurrent CGI process swept it first), or
            # not ours to remove — either way, nothing to do.
            continue


def _cache_path(endpoint, query):
    """Compute the on-disk file path for one (endpoint, query) cache entry.

    Args:
        endpoint: SenseCAP/Open-Meteo endpoint name the cached response
            belongs to (e.g. "view_latest_telemetry_data").
        query: dict of query parameters for the request; entries whose
            value is None are dropped before hashing so that "param not
            supplied" and "param explicitly None" hash identically.

    Returns:
        Absolute path to a "<sha256 hex digest>.json" file under
        `CACHE_DIR`. The digest is taken over a canonical
        "endpoint?k1=v1&k2=v2" string built from the query's non-None
        entries sorted by key, so the same logical request always maps to
        the same cache file regardless of the order its params were built
        in.
    """
    clean = {k: v for k, v in query.items() if v is not None}
    key = endpoint + "?" + "&".join(f"{k}={clean[k]}" for k in sorted(clean))
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, f"{digest}.json")


def read(endpoint, query):
    """Look up a still-fresh cache entry for one (endpoint, query) request.

    Args:
        endpoint: SenseCAP/Open-Meteo endpoint name to look up (see
            `_cache_path`).
        query: dict of query parameters for the request (see `_cache_path`).

    Returns:
        (status, body_bytes) if a fresh entry exists, else None.

        Freshness is judged at read time — (now - freshness_ms) compared against
        the max_age_ms recorded at write time — not by when it was fetched, so a
        single write() stays valid across many reads as long as the underlying
        data is still within its known update cadence. Any problem reading the
        cache (missing file, corrupt JSON, bad permissions) is just a cache miss.
    """
    path = _cache_path(endpoint, query)
    try:
        with open(path, "r", encoding="utf-8") as f:
            entry = json.load(f)
        # Age is measured from the data's own freshness timestamp, not from
        # when this file was written — see the write() docstring below.
        age_ms = round(time.time() * 1000) - entry["freshness_ms"]
        if age_ms >= entry["max_age_ms"]:
            return None  # entry has expired
        return entry["status"], bytes.fromhex(entry["body_hex"])
    except (OSError, ValueError, KeyError, TypeError):
        # Missing file, corrupt/truncated JSON, or an entry missing an
        # expected key — all treated identically as "no usable cache entry".
        return None


def write(endpoint, query, status, body_bytes, freshness_ms, max_age_ms):
    """Persist one (endpoint, query) response to the on-disk cache.

    Args:
        endpoint: SenseCAP/Open-Meteo endpoint name the response belongs to.
        query: dict of query parameters for the request.
        status: HTTP status code of the response being cached (int).
        body_bytes: raw response body to cache, as bytes; stored hex-encoded
            since JSON can't hold arbitrary binary data directly.
        freshness_ms: epoch-millisecond timestamp the cache's age is
            measured from on a later `read()` — the data's own timestamp,
            not necessarily the moment it was fetched (e.g. the reading's
            own SenseCAP timestamp, so re-fetching the same still-current
            reading doesn't reset the freshness clock). A None value means
            the caller couldn't determine one, so nothing is cached (there'd
            be no way to judge staleness on the next read) — see below.
        max_age_ms: how long, in milliseconds, the entry stays fresh once
            `freshness_ms` has elapsed; must be a non-negative number of
            milliseconds appropriate to how often the underlying data
            actually changes (e.g. 5 minutes for SenseCAP telemetry, 24
            hours for the near-static device position/name lookup).

    Returns:
        None. Writing is best-effort: any failure is swallowed rather than
        propagated, since caching is purely an optimization and must never
        cause a request to fail.
    """
    if freshness_ms is None:
        return
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        # Piggyback the sweep on writes rather than reads: writes are the
        # only thing that can grow the directory, and they are already the
        # slower, less frequent path (a read that hits stays a single
        # open()).
        _sweep(time.time())
        path = _cache_path(endpoint, query)
        entry = {
            "status": status,
            "body_hex": body_bytes.hex(),
            "freshness_ms": freshness_ms,
            "max_age_ms": max_age_ms,
        }
        # Write to a process-unique temp file first, then atomically rename
        # it into place, so a concurrent CGI process reading the same cache
        # file never observes a partially-written entry.
        tmp_path = f"{path}.{os.getpid()}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(entry, f)
        os.replace(tmp_path, path)  # atomic — a concurrent reader never sees a half-written file
    except OSError:
        pass  # caching is a pure optimization; never fail the request over it
