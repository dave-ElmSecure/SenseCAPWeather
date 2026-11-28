"""Tests for apache/cgi-bin/current_weather_txt.py.

Covers render_page()'s HTML output for the error/empty/populated-readings
cases (including HTML-escaping and the device-name title suffix), plus
main()'s end-to-end behavior: a successful run, a tolerated device-name
lookup failure, and a config-load failure rendering an HTML (not JSON)
error page.
"""
import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import current_weather_txt as endpoint


class RenderPageTests(unittest.TestCase):
    """Unit tests for current_weather_txt.render_page()."""

    def test_error_renders_error_paragraph(self):
        """An `error` message must render as a `<p class="error">` containing that message."""
        html = endpoint.render_page([], error="boom")
        self.assertIn('class="error"', html)
        self.assertIn("boom", html)

    def test_no_readings_renders_placeholder(self):
        """An empty readings list with no error must render the "No readings available" placeholder text."""
        html = endpoint.render_page([])
        self.assertIn("No readings available", html)

    def test_readings_render_as_table_rows(self):
        """Readings must render as `<table>` rows showing their label/display value, plus an "As of" freshness line."""
        readings = [{"label": "Air Temperature", "display": "0 °C / 32 °F", "time": "2024-01-01T00:00:00Z"}]
        html = endpoint.render_page(readings, tz_name="UTC")
        self.assertIn("<table>", html)
        self.assertIn("Air Temperature", html)
        self.assertIn("0 °C / 32 °F", html)
        self.assertIn("As of", html)

    def test_html_is_escaped(self):
        """A reading's label/display containing HTML-significant characters must be escaped in the output."""
        readings = [{"label": "<script>", "display": "<b>x</b>", "time": None}]
        html = endpoint.render_page(readings)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_device_name_appends_to_title(self):
        """A supplied `device_name` must append " - <name>" to the page title."""
        html = endpoint.render_page([], error="x", device_name="Backyard")
        self.assertIn("SenseCAP Weather - Backyard", html)

    def test_no_device_name_uses_bare_title(self):
        """With no `device_name`, the page title must be the bare "SenseCAP Weather" with no suffix."""
        html = endpoint.render_page([], error="x")
        self.assertIn("<title>SenseCAP Weather</title>", html)


class MainTests(unittest.TestCase):
    """Unit tests for current_weather_txt.main()."""

    def test_successful_run_renders_html(self):
        """A successful fetch must respond 200 with an HTML page including the device name and a converted (Celsius->Fahrenheit) value."""
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4097, "measurement_value": 20, "time": "2024-01-01T00:00:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.object(endpoint, "get_device_name", return_value="Backyard"), \
             mock.patch.object(endpoint, "fetch_station_status", side_effect=common.ApiError(502, "down")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, headers, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(b"Backyard", response_body)
        self.assertIn(b"68", response_body)  # 20C -> 68F

    def test_device_name_lookup_failure_is_tolerated(self):
        """A failed device-name lookup must not fail the request — the page must still render (title suffix simply omitted)."""
        body = b'{"code": "0", "data": []}'
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.object(endpoint, "get_device_name", side_effect=RuntimeError("down")), \
             mock.patch.object(endpoint, "fetch_station_status", side_effect=common.ApiError(502, "down")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertIn(b"No readings available", response_body)

    def test_config_error_renders_html_error_page(self):
        """A config-load failure must render an HTML error page (not a JSON error body) with the failure's status/message."""
        with mock.patch.object(common, "load_config", side_effect=common.ApiError(500, "no config")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, headers, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 500 Internal Server Error")
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(b"no config", response_body)


if __name__ == "__main__":
    unittest.main()
