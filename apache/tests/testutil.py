"""Shared test helpers for apache/tests/*.

Puts apache/cgi-bin on sys.path (mirroring how each CGI script inserts its
own directory at the top of its `if __name__ == "__main__":` block) so
`import _common`, `import _measurements`, etc. work the same way here as
they do in the scripts under test. Import this before importing any
cgi-bin module.
"""
import io
import os
import sys
import tempfile
from unittest import mock

# Absolute path to apache/cgi-bin, derived from this file's own location
# (apache/tests/testutil.py -> apache/cgi-bin) so it resolves regardless of
# the test runner's working directory.
CGI_BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cgi-bin")
if CGI_BIN not in sys.path:
    sys.path.insert(0, CGI_BIN)

# Station records (_records.py) persist to disk; point them at a throwaway
# directory for the whole test run so no test writes into apache/data/.
os.environ["SENSECAP_APACHE_DATA_DIR"] = tempfile.mkdtemp(prefix="sensecap-apache-tests-")


class FakeHTTPResponse:
    """Stand-in for the object urllib.request.urlopen() yields as a context
    manager, supporting the two members this codebase's fetch helpers use
    (.status, .read())."""

    def __init__(self, status, body):
        """Create a fake response with a given status and body.

        Args:
            status: HTTP status code the fake response reports via
                `.status` (int).
            body: response body; a plain `str` is UTF-8 encoded to bytes,
                a `bytes` value is stored as-is.
        """
        # HTTP status code the fake response reports.
        self.status = status
        # Response body bytes, as `.read()` returns them.
        self._body = body if isinstance(body, bytes) else body.encode("utf-8")

    def read(self):
        """Return the fake response body, mirroring `http.client.HTTPResponse.read()`."""
        return self._body

    def __enter__(self):
        """Support use as a context manager, mirroring urlopen()'s return value."""
        return self

    def __exit__(self, *exc_info):
        """No cleanup needed; never suppresses an exception."""
        return False


def fake_urlopen(status, body):
    """Returns a value suitable as urllib.request.urlopen's mocked return
    value: `mock.patch("urllib.request.urlopen", return_value=fake_urlopen(200, b"..."))`.

    Args:
        status: HTTP status code the fake response should report.
        body: response body (str or bytes) the fake response should return
            from `.read()`.

    Returns:
        A `FakeHTTPResponse` wrapping `status`/`body`.
    """
    return FakeHTTPResponse(status, body)


class _StdoutStub:
    """Minimal stand-in for sys.stdout exposing just .buffer, since every
    response-writing function in this codebase writes to sys.stdout.buffer
    directly rather than sys.stdout itself."""

    def __init__(self):
        """Create the stub with a fresh in-memory buffer backing `.buffer`."""
        # In-memory byte buffer that captures everything written to
        # `sys.stdout.buffer` while this stub is installed.
        self.buffer = io.BytesIO()


def run_capturing_stdout(callable_with_no_args):
    """Runs `callable_with_no_args` with sys.stdout swapped for a buffer,
    returning the raw bytes written to sys.stdout.buffer.

    Args:
        callable_with_no_args: a zero-argument callable (typically a CGI
            script's `main()` or a lambda wrapping `common.run(...)`) whose
            stdout output should be captured instead of printed.

    Returns:
        The raw bytes the callable wrote to `sys.stdout.buffer`.
    """
    stub = _StdoutStub()
    with mock.patch("sys.stdout", stub):
        callable_with_no_args()
    return stub.buffer.getvalue()


def split_response(raw_bytes):
    """Splits a respond()/respond_json()/respond_html() output into
    (status_line, headers_dict, body_bytes).

    Args:
        raw_bytes: the complete CGI response as written by
            `_common.respond`/`respond_json`/`respond_html` — a
            "Status: ...\\r\\nHeader: value\\r\\n\\r\\n<body>" byte string.

    Returns:
        A `(status_line, headers, body)` tuple: `status_line` is the first
        header line (e.g. "Status: 200 OK") as a string; `headers` is a
        dict of the remaining header lines' key/value pairs; `body` is the
        raw response body bytes.
    """
    header_blob, _, body = raw_bytes.partition(b"\r\n\r\n")
    lines = header_blob.decode("utf-8").split("\r\n")
    status_line = lines[0]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, _, value = line.partition(":")
            headers[key.strip()] = value.strip()
    return status_line, headers, body


# Baseline fake config.ini values, in the same shape `_common.load_config()`
# returns, used across the test suite as a valid starting point that
# individual tests can copy and override as needed.
FAKE_CONFIG = {
    "host": "https://sensecap.example/openapi",
    "api_id": "test-api-id",
    "api_key": "test-api-key",
    "device_eui": "2CF7F1C0DEFA0000",
    "timezone": "UTC",
}
