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

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")


def _cache_path(endpoint, query):
    clean = {k: v for k, v in query.items() if v is not None}
    key = endpoint + "?" + "&".join(f"{k}={clean[k]}" for k in sorted(clean))
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, f"{digest}.json")


def read(endpoint, query):
    """Returns (status, body_bytes) if a fresh entry exists, else None.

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
        age_ms = round(time.time() * 1000) - entry["freshness_ms"]
        if age_ms >= entry["max_age_ms"]:
            return None
        return entry["status"], bytes.fromhex(entry["body_hex"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write(endpoint, query, status, body_bytes, freshness_ms, max_age_ms):
    """`freshness_ms` is the timestamp the cache's age is measured from — the
    data's own timestamp, not necessarily when it was fetched. A None
    freshness_ms means the caller couldn't determine one, so nothing is
    cached (there'd be no way to judge staleness on the next read).
    """
    if freshness_ms is None:
        return
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        path = _cache_path(endpoint, query)
        entry = {
            "status": status,
            "body_hex": body_bytes.hex(),
            "freshness_ms": freshness_ms,
            "max_age_ms": max_age_ms,
        }
        tmp_path = f"{path}.{os.getpid()}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(entry, f)
        os.replace(tmp_path, path)  # atomic — a concurrent reader never sees a half-written file
    except OSError:
        pass  # caching is a pure optimization; never fail the request over it
