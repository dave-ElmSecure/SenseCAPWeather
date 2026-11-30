"""Tests for daemons/include/src/http_client.py.

Covers logged_request()'s success/non-2xx/HTTPError/URLError/timeout
outcomes, confirming each is logged with the correct SUCCESS/FAILURE
prefix, recorded on the status tracker, and returned or raised as
documented — plus that the status_tracker argument is genuinely optional,
and that redact_url() keeps credentials in a URL's query string out of
every one of those log lines.
"""
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest import mock

import testutil  # noqa: F401

import daemon_logging
import daemon_status
import http_client


class HttpClientTests(unittest.TestCase):
    """Unit tests for http_client.logged_request()."""

    def setUp(self):
        """Create a real DailyRotatingLogger and StatusTracker backed by a temp directory, so log/status output can be inspected directly."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)

    def _log_contents(self):
        """Return the full text currently written to the active log file."""
        with open(self.logger.active_path, encoding="utf-8") as f:
            return f.read()

    def test_successful_request_returns_status_and_body_and_logs_success(self):
        """A 2xx response must be returned as (status, body), logged with a SUCCESS prefix, and counted as a success."""
        request = urllib.request.Request("http://example.test/ok")
        response = mock.MagicMock()
        response.status = 200
        response.read.return_value = b"body"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            status, body = http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertEqual((status, body), (200, b"body"))
        self.assertIn("SUCCESS: test-op", self._log_contents())
        self.assertEqual(self.status_tracker.state["requests_succeeded"], 1)

    def test_non_2xx_response_is_returned_not_raised_and_logged_as_failure(self):
        """A completed non-2xx response must be returned (not raised), logged with a FAILURE prefix, and counted as a failure."""
        request = urllib.request.Request("http://example.test/bad")
        response = mock.MagicMock()
        response.status = 500
        response.read.return_value = b"error body"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            status, body = http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertEqual((status, body), (500, b"error body"))
        self.assertIn("FAILURE: test-op", self._log_contents())
        self.assertEqual(self.status_tracker.state["requests_failed"], 1)

    def test_http_error_is_treated_as_a_completed_response(self):
        """An HTTPError (server responded with a non-2xx status) must be treated as a completed response, not raised as RequestFailed."""
        request = urllib.request.Request("http://example.test/404")
        exc = urllib.error.HTTPError("http://example.test/404", 404, "not found", {}, None)
        exc.read = lambda: b"not found body"

        with mock.patch("urllib.request.urlopen", side_effect=exc):
            status, body = http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertEqual((status, body), (404, b"not found body"))
        self.assertEqual(self.status_tracker.state["requests_failed"], 1)

    def test_url_error_raises_request_failed_and_logs_failure(self):
        """A URLError (host unreachable) must raise RequestFailed, having already logged a FAILURE line and recorded the failure."""
        request = urllib.request.Request("http://example.test/unreachable")
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaises(http_client.RequestFailed):
                http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

        self.assertIn("FAILURE: test-op", self._log_contents())
        self.assertEqual(self.status_tracker.state["requests_failed"], 1)

    def test_timeout_raises_request_failed(self):
        """A socket timeout must raise RequestFailed."""
        request = urllib.request.Request("http://example.test/slow")
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(http_client.RequestFailed):
                http_client.logged_request(request, "test-op", self.logger, self.status_tracker)

    def test_status_tracker_is_optional(self):
        """Passing status_tracker=None must still work — the request completes normally with no tracker update."""
        request = urllib.request.Request("http://example.test/ok")
        response = mock.MagicMock()
        response.status = 200
        response.read.return_value = b"body"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            status, body = http_client.logged_request(request, "test-op", self.logger, status_tracker=None)
        self.assertEqual(status, 200)


class RedactUrlTests(unittest.TestCase):
    """Unit tests for http_client.redact_url()."""

    def test_password_value_is_replaced_with_eight_asterisks(self):
        """A PASSWORD query parameter's value must be masked, and masked to a fixed eight characters rather than its real length."""
        redacted = http_client.redact_url("http://example.test/upload?ID=KTEST1&PASSWORD=GjB2ZC5B&tempf=54.7")

        self.assertNotIn("GjB2ZC5B", redacted)
        self.assertIn("PASSWORD=********", redacted)

    def test_masking_is_fixed_width_regardless_of_secret_length(self):
        """A long and a short secret must both mask to the same eight characters, so the log never leaks the credential's length."""
        short = http_client.redact_url("http://example.test/u?PASSWORD=ab")
        long = http_client.redact_url("http://example.test/u?PASSWORD=" + "z" * 64)

        self.assertEqual(short, long)

    def test_non_secret_parameters_are_preserved(self):
        """Every other query parameter, and the URL's scheme/host/path, must survive redaction unchanged."""
        redacted = http_client.redact_url("http://example.test/upload?ID=KTEST1&PASSWORD=secret&tempf=54.7&action=updateraw")

        self.assertIn("ID=KTEST1", redacted)
        self.assertIn("tempf=54.7", redacted)
        self.assertIn("action=updateraw", redacted)
        self.assertTrue(redacted.startswith("http://example.test/upload?"))

    def test_parameter_name_match_is_case_insensitive(self):
        """Weather Underground's uppercase PASSWORD and a lowercase password must both be redacted."""
        for name in ("PASSWORD", "password", "PassWord", "passwd", "pass"):
            with self.subTest(name=name):
                self.assertNotIn("secret", http_client.redact_url(f"http://example.test/u?{name}=secret"))

    def test_weathercloud_key_and_openweathermap_appid_are_redacted(self):
        """The upload keys other publishers carry in the query string (`key`, `appid`) must be masked too."""
        redacted = http_client.redact_url("http://example.test/u?wid=W1&key=k3y&appid=app1d&temp=200")
        self.assertNotIn("k3y", redacted)
        self.assertNotIn("app1d", redacted)
        self.assertIn("wid=W1", redacted)
        self.assertIn("temp=200", redacted)

    def test_url_without_query_string_is_returned_unchanged(self):
        """A URL with no query string must be returned byte-for-byte unchanged, not round-tripped through the parser."""
        url = "https://sensecap.seeed.cc/openapi/view_latest_telemetry_data"

        self.assertEqual(http_client.redact_url(url), url)

    def test_url_without_secret_parameters_is_returned_unchanged(self):
        """A query string containing no secret parameter must be returned unchanged, so ordinary URLs aren't re-encoded in the log."""
        url = "https://sensecap.seeed.cc/openapi/view_latest_telemetry_data?device_eui=2CF7F1C072300173"

        self.assertEqual(http_client.redact_url(url), url)


class RedactionInLoggedRequestTests(unittest.TestCase):
    """Confirms every log line and status detail logged_request() can emit is redacted, not just the success path."""

    SECRET_URL = "http://example.test/upload?ID=KTEST1&PASSWORD=GjB2ZC5B&tempf=54.7"

    def setUp(self):
        """Create a real DailyRotatingLogger and StatusTracker backed by a temp directory, so log/status output can be inspected directly."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.logger = daemon_logging.DailyRotatingLogger("testd", log_dir=self._tmpdir.name)
        self.addCleanup(self.logger.close)
        self.status_tracker = daemon_status.StatusTracker("testd", status_dir=self._tmpdir.name)

    def _log_contents(self):
        """Return the full text currently written to the active log file."""
        with open(self.logger.active_path, encoding="utf-8") as f:
            return f.read()

    def _assert_secret_absent(self):
        """Fail if the raw credential appears anywhere in the log file or the status tracker's recorded error detail."""
        self.assertNotIn("GjB2ZC5B", self._log_contents())
        self.assertNotIn("GjB2ZC5B", str(self.status_tracker.state))

    def test_success_line_is_redacted(self):
        """The SUCCESS line for a 2xx upload must not contain the station key."""
        request = urllib.request.Request(self.SECRET_URL)
        response = mock.MagicMock()
        response.status = 200
        response.read.return_value = b"success"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            http_client.logged_request(request, "pws-upload", self.logger, self.status_tracker)

        self.assertIn("SUCCESS: pws-upload", self._log_contents())
        self._assert_secret_absent()

    def test_non_2xx_failure_line_and_status_detail_are_redacted(self):
        """A non-2xx response logs a FAILURE line and records an error detail — the credential must appear in neither."""
        request = urllib.request.Request(self.SECRET_URL)
        response = mock.MagicMock()
        response.status = 401
        response.read.return_value = b"denied"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            http_client.logged_request(request, "pws-upload", self.logger, self.status_tracker)

        self.assertIn("FAILURE: pws-upload", self._log_contents())
        self._assert_secret_absent()

    def test_url_error_reason_is_redacted(self):
        """The DNS/connection failure path builds its own message from the URL — that message, the log line, and the raised reason must all be redacted."""
        request = urllib.request.Request(self.SECRET_URL)

        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("name resolution")):
            with self.assertRaises(http_client.RequestFailed) as raised:
                http_client.logged_request(request, "pws-upload", self.logger, self.status_tracker)

        self.assertNotIn("GjB2ZC5B", raised.exception.reason)
        self._assert_secret_absent()

    def test_timeout_reason_is_redacted(self):
        """The timeout path also builds its message from the URL and must redact it too."""
        request = urllib.request.Request(self.SECRET_URL)

        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(http_client.RequestFailed) as raised:
                http_client.logged_request(request, "pws-upload", self.logger, self.status_tracker)

        self.assertNotIn("GjB2ZC5B", raised.exception.reason)
        self._assert_secret_absent()

    def test_request_itself_is_sent_with_the_real_password(self):
        """Redaction must apply only to what is logged — the request actually sent must still carry the real credential, or the upload would fail."""
        request = urllib.request.Request(self.SECRET_URL)
        response = mock.MagicMock()
        response.status = 200
        response.read.return_value = b"success"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            http_client.logged_request(request, "pws-upload", self.logger, self.status_tracker)

        self.assertIn("PASSWORD=GjB2ZC5B", urlopen.call_args.args[0].full_url)

    def test_caller_supplied_logged_url_replaces_the_real_one_everywhere(self):
        """A `logged_url` override is what reaches the log and status detail, for secrets redact_url() can't find (AWEKAS, ntfy)."""
        request = urllib.request.Request("http://example.test/u?val=user;GjB2ZC5B;01.01.2026")
        response = mock.MagicMock()
        response.status = 500
        response.read.return_value = b"err"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=response):
            http_client.logged_request(
                request, "awekas", self.logger, self.status_tracker,
                logged_url="http://example.test/u?val=user;********;01.01.2026",
            )

        self.assertIn("val=user;********;01.01.2026", self._log_contents())
        self._assert_secret_absent()


if __name__ == "__main__":
    unittest.main()
