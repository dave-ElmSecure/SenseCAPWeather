"""Shared test helpers for daemons/poller/tests/*.

Puts daemons/poller/src and daemons/include/src on sys.path, mirroring
poller.py's own sys.path setup, so `import config`, `import poller`, etc.
work the same way here as in the daemon itself.
"""
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
POLLER_SRC = os.path.normpath(os.path.join(_TESTS_DIR, "..", "src"))
INCLUDE_SRC = os.path.normpath(os.path.join(_TESTS_DIR, "..", "..", "include", "src"))
for path in (POLLER_SRC, INCLUDE_SRC):
    if path not in sys.path:
        sys.path.insert(0, path)
