import io
import unittest
from unittest import mock

import testutil  # noqa: F401

import daemon_status
import status_report


class MainTests(unittest.TestCase):
    def test_no_status_recorded_returns_1(self):
        with mock.patch.object(daemon_status, "load_status", return_value=None), \
             mock.patch("sys.stdout", io.StringIO()) as out:
            exit_code = status_report.main()
        self.assertEqual(exit_code, 1)
        self.assertIn("no status recorded yet", out.getvalue())

    def test_existing_status_returns_0_and_prints_report(self):
        state = daemon_status.StatusTracker._default_state()
        state["requests_total"] = 3
        with mock.patch.object(daemon_status, "load_status", return_value=state), \
             mock.patch("sys.stdout", io.StringIO()) as out:
            exit_code = status_report.main()
        self.assertEqual(exit_code, 0)
        self.assertIn("HTTP requests handled: 3", out.getvalue())


if __name__ == "__main__":
    unittest.main()
