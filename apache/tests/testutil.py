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
from unittest import mock

CGI_BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cgi-bin")
if CGI_BIN not in sys.path:
    sys.path.insert(0, CGI_BIN)


class FakeHTTPResponse:
    """Stand-in for the object urllib.request.urlopen() yields as a context
    manager, supporting the two members this codebase's fetch helpers use
    (.status, .read())."""

    def __init__(self, status, body):
        self.status = status
        self._body = body if isinstance(body, bytes) else body.encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def fake_urlopen(status, body):
    """Returns a value suitable as urllib.request.urlopen's mocked return
    value: `mock.patch("urllib.request.urlopen", return_value=fake_urlopen(200, b"..."))`."""
    return FakeHTTPResponse(status, body)


class _StdoutStub:
    """Minimal stand-in for sys.stdout exposing just .buffer, since every
    response-writing function in this codebase writes to sys.stdout.buffer
    directly rather than sys.stdout itself."""

    def __init__(self):
        self.buffer = io.BytesIO()


def run_capturing_stdout(callable_with_no_args):
    """Runs `callable_with_no_args` with sys.stdout swapped for a buffer,
    returning the raw bytes written to sys.stdout.buffer."""
    stub = _StdoutStub()
    with mock.patch("sys.stdout", stub):
        callable_with_no_args()
    return stub.buffer.getvalue()


def split_response(raw_bytes):
    """Splits a respond()/respond_json()/respond_html() output into
    (status_line, headers_dict, body_bytes)."""
    header_blob, _, body = raw_bytes.partition(b"\r\n\r\n")
    lines = header_blob.decode("utf-8").split("\r\n")
    status_line = lines[0]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, _, value = line.partition(":")
            headers[key.strip()] = value.strip()
    return status_line, headers, body


FAKE_CONFIG = {
    "host": "https://sensecap.example/openapi",
    "api_id": "test-api-id",
    "api_key": "test-api-key",
    "device_eui": "2CF7F1C0DEFA0000",
    "timezone": "UTC",
}
