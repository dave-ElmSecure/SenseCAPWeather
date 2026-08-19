"""Tests for daemons/publishers/weather_underground/src/status_report.py.

Covers main()'s two outcomes: no status recorded yet (exit code 1, an
explanatory message) and an existing status file (exit code 0, the
rendered report — headed by this daemon's own DAEMON_NAME — printed to
stdout).
"""
import io
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_status
import status_report


class MainTests(unittest.TestCase):
    """Unit tests for status_report.main()."""

    def test_no_status_recorded_returns_1(self):
        """With no status file (daemon never run), main() must print the "never recorded" message and return exit code 1."""
        with mock.patch.object(daemon_status, "load_status", return_value=None), \
             mock.patch("sys.stdout", io.StringIO()) as out:
            exit_code = status_report.main()
        self.assertEqual(exit_code, 1)
        self.assertIn("no status recorded yet", out.getvalue())

    def test_existing_status_returns_0(self):
        """With an existing status file, main() must print a report headed by this daemon's own name and return exit code 0."""
        state = daemon_status.StatusTracker._default_state()
        with mock.patch.object(daemon_status, "load_status", return_value=state), \
             mock.patch("sys.stdout", io.StringIO()) as out:
            exit_code = status_report.main()
        self.assertEqual(exit_code, 0)
        self.assertIn("sensecap-wu-publisher status:", out.getvalue())


if __name__ == "__main__":
    unittest.main()
