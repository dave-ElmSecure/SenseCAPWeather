import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import current_weather_txt as endpoint


class RenderPageTests(unittest.TestCase):
    def test_error_renders_error_paragraph(self):
        html = endpoint.render_page([], error="boom")
        self.assertIn('class="error"', html)
        self.assertIn("boom", html)

    def test_no_readings_renders_placeholder(self):
        html = endpoint.render_page([])
        self.assertIn("No readings available", html)

    def test_readings_render_as_table_rows(self):
        readings = [{"label": "Air Temperature", "display": "0 °C / 32 °F", "time": "2024-01-01T00:00:00Z"}]
        html = endpoint.render_page(readings, tz_name="UTC")
        self.assertIn("<table>", html)
        self.assertIn("Air Temperature", html)
        self.assertIn("0 °C / 32 °F", html)
        self.assertIn("As of", html)

    def test_html_is_escaped(self):
        readings = [{"label": "<script>", "display": "<b>x</b>", "time": None}]
        html = endpoint.render_page(readings)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_device_name_appends_to_title(self):
        html = endpoint.render_page([], error="x", device_name="Backyard")
        self.assertIn("SenseCAP Weather - Backyard", html)

    def test_no_device_name_uses_bare_title(self):
        html = endpoint.render_page([], error="x")
        self.assertIn("<title>SenseCAP Weather</title>", html)


class MainTests(unittest.TestCase):
    def test_successful_run_renders_html(self):
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4097, "measurement_value": 20, "time": "2024-01-01T00:00:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.object(endpoint, "get_device_name", return_value="Backyard"), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, headers, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(b"Backyard", response_body)
        self.assertIn(b"68", response_body)  # 20C -> 68F

    def test_device_name_lookup_failure_is_tolerated(self):
        body = b'{"code": "0", "data": []}'
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.object(endpoint, "get_device_name", side_effect=RuntimeError("down")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertIn(b"No readings available", response_body)

    def test_config_error_renders_html_error_page(self):
        with mock.patch.object(common, "load_config", side_effect=common.ApiError(500, "no config")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": ""}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, headers, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 500 Internal Server Error")
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(b"no config", response_body)


if __name__ == "__main__":
    unittest.main()
