"""Shared test helpers for daemons/include/tests/*.

Puts daemons/include/src on sys.path so `import daemon_logging`, etc. work
the same way here as they do for any daemon that imports these shared
modules.
"""
import os
import sys

INCLUDE_SRC = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
)
if INCLUDE_SRC not in sys.path:
    sys.path.insert(0, INCLUDE_SRC)
