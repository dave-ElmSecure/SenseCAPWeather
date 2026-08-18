import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import current_weather as endpoint


class RenderTileTests(unittest.TestCase):
    def test_wind_direction_shows_compass_sub_label(self):
        reading = {"measurement_id": "4104", "label": "Wind Direction", "value": 90, "display": "90 °"}
        html = endpoint.render_tile(reading)
        self.assertIn('tile-sub">E<', html)

    def test_wind_direction_with_unparseable_value_omits_sub(self):
        reading = {"measurement_id": "4104", "label": "Wind Direction", "value": None, "display": "— °"}
        html = endpoint.render_tile(reading)
        self.assertNotIn("tile-sub", html)

    def test_uv_index_adds_risk_badge(self):
        reading = {"measurement_id": "4190", "label": "UV Index", "value": 9, "display": "9"}
        html = endpoint.render_tile(reading)
        self.assertIn('badge critical', html)
        self.assertIn("Very High", html)

    def test_generic_measurement_has_no_extra_or_sub(self):
        reading = {"measurement_id": "4098", "label": "Air Humidity", "value": 55, "display": "55 %"}
        html = endpoint.render_tile(reading)
        self.assertNotIn("tile-sub", html)
        self.assertNotIn("badge", html)

    def test_label_and_value_are_escaped(self):
        reading = {"measurement_id": "9999", "label": "<x>", "value": 1, "display": "<y>"}
        html = endpoint.render_tile(reading)
        self.assertIn("&lt;x&gt;", html)
        self.assertIn("&lt;y&gt;", html)


class RenderAirQualityTileTests(unittest.TestCase):
    def test_missing_position_renders_nothing(self):
        self.assertEqual(endpoint.render_air_quality_tile(None, None), "")

    def test_open_meteo_failure_renders_nothing(self):
        with mock.patch.object(endpoint, "get_air_quality", side_effect=RuntimeError("down")):
            self.assertEqual(endpoint.render_air_quality_tile(1.0, 2.0), "")

    def test_successful_fetch_renders_tile_with_badge(self):
        with mock.patch.object(endpoint, "get_air_quality", return_value={"aqi": 42, "pm2_5": 5.5, "pm10": 10}):
            html = endpoint.render_air_quality_tile(1.0, 2.0)
        self.assertIn("Air Quality", html)
        self.assertIn('badge good', html)
        self.assertIn("PM2.5 5.5", html)

    def test_missing_pm25_omits_sub_line(self):
        with mock.patch.object(endpoint, "get_air_quality", return_value={"aqi": 42, "pm2_5": None, "pm10": None}):
            html = endpoint.render_air_quality_tile(1.0, 2.0)
        self.assertNotIn("tile-sub", html)


class RenderHourCardTests(unittest.TestCase):
    def test_renders_temperature_and_pop(self):
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": 72, "unit": "F",
                "icon_key": "sun", "short_forecast": "Sunny", "pop": 20}
        html = endpoint.render_hour_card(hour, "UTC", {})
        self.assertIn("72°F", html)
        self.assertIn("20%", html)

    def test_missing_temperature_shows_dash(self):
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": None, "unit": "F",
                 "icon_key": "sun", "short_forecast": "Sunny", "pop": None}
        html = endpoint.render_hour_card(hour, "UTC", {})
        self.assertIn(">—<", html)
        self.assertNotIn("h-pop", html)

    def test_nearby_aqi_is_shown(self):
        epoch_ms = endpoint._nws_time_to_epoch_ms("2024-01-01T12:00:00+00:00")
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": 72, "unit": "F",
                "icon_key": "sun", "short_forecast": "Sunny", "pop": None}
        html = endpoint.render_hour_card(hour, "UTC", {epoch_ms: 40})
        self.assertIn("AQI 40", html)


class RenderDayCardTests(unittest.TestCase):
    def test_renders_high_low_and_description(self):
        day = {"date": "2024-01-01T06:00:00+00:00", "high": 75, "low": 55, "unit": "F",
               "icon_key": "sun", "short_forecast": "Sunny"}
        html = endpoint.render_day_card(day, "UTC", {})
        self.assertIn("75°", html)
        self.assertIn("55°", html)
        self.assertIn("Sunny", html)

    def test_missing_high_low_shows_dash(self):
        day = {"date": "2024-01-01T06:00:00+00:00", "high": None, "low": None, "unit": "F",
               "icon_key": "moon", "short_forecast": ""}
        html = endpoint.render_day_card(day, "UTC", {})
        self.assertIn(">—<", html)

    def test_matching_daily_aqi_adds_badge(self):
        day = {"date": "2024-01-01T06:00:00+00:00", "high": 75, "low": 55, "unit": "F",
               "icon_key": "sun", "short_forecast": "Sunny"}
        html = endpoint.render_day_card(day, "UTC", {"2024-01-01": 120})
        self.assertIn("AQI 120", html)
        self.assertIn("badge serious", html)


class RenderForecastSectionTests(unittest.TestCase):
    def test_no_position_shows_unavailable_message(self):
        html = endpoint.render_forecast_section(None, None, "UTC", position_error="no position on file")
        self.assertIn("Forecast unavailable", html)
        self.assertIn("no position on file", html)

    def test_nws_failure_shows_unavailable_message(self):
        with mock.patch.object(endpoint, "get_hourly_forecast", side_effect=common.ApiError(502, "NWS down")):
            html = endpoint.render_forecast_section(1.0, 2.0, "UTC")
        self.assertIn("Forecast unavailable", html)
        self.assertIn("NWS down", html)

    def test_successful_forecast_renders_sections(self):
        hourly = [{"time": "2024-01-01T12:00:00+00:00", "temperature": 70, "unit": "F",
                    "icon_key": "sun", "short_forecast": "Sunny", "pop": None}]
        daily = [{"date": "2024-01-01T06:00:00+00:00", "high": 75, "low": 55, "unit": "F",
                   "icon_key": "sun", "short_forecast": "Sunny"}]
        with mock.patch.object(endpoint, "get_hourly_forecast", return_value=hourly), \
             mock.patch.object(endpoint, "get_daily_forecast", return_value=daily), \
             mock.patch.object(endpoint, "get_air_quality_forecast", return_value={"hourly": {}, "daily": {}}):
            html = endpoint.render_forecast_section(1.0, 2.0, "UTC")
        self.assertIn("24-Hour Forecast", html)
        self.assertIn("7-Day Forecast", html)

    def test_aqi_forecast_failure_does_not_break_nws_forecast(self):
        hourly = [{"time": "2024-01-01T12:00:00+00:00", "temperature": 70, "unit": "F",
                    "icon_key": "sun", "short_forecast": "Sunny", "pop": None}]
        with mock.patch.object(endpoint, "get_hourly_forecast", return_value=hourly), \
             mock.patch.object(endpoint, "get_daily_forecast", return_value=[]), \
             mock.patch.object(endpoint, "get_air_quality_forecast", side_effect=RuntimeError("down")):
            html = endpoint.render_forecast_section(1.0, 2.0, "UTC")
        self.assertIn("24-Hour Forecast", html)


class RenderPageTests(unittest.TestCase):
    def test_error_shows_error_message(self):
        html = endpoint.render_page([], error="boom")
        self.assertIn("boom", html)

    def test_no_readings_shows_placeholder(self):
        html = endpoint.render_page([])
        self.assertIn("No readings available", html)

    def test_readings_include_air_quality_and_forecast_html(self):
        readings = [{"measurement_id": "4098", "label": "Air Humidity", "value": 55, "display": "55 %", "time": "2024-01-01T00:00:00Z"}]
        html = endpoint.render_page(readings, air_quality_html="<div>AQ</div>", forecast_html="<div>FC</div>")
        self.assertIn("<div>AQ</div>", html)
        self.assertIn("<div>FC</div>", html)

    def test_device_eui_is_embedded_as_json(self):
        html = endpoint.render_page([], device_eui="ABC\"DEF")
        self.assertIn('"ABC\\"DEF"', html)


class MainTests(unittest.TestCase):
    def test_successful_run_renders_full_page(self):
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4097, "measurement_value": 20, "time": "2024-01-01T00:00:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.object(endpoint, "get_device_position", return_value=(1.0, 2.0)), \
             mock.patch.object(endpoint, "get_device_name", return_value="Backyard"), \
             mock.patch.object(endpoint, "render_forecast_section", return_value="<div>FC</div>"), \
             mock.patch.object(endpoint, "render_air_quality_tile", return_value="<div>AQ</div>"), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, headers, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(b"Backyard", response_body)
        self.assertIn(b"<div>FC</div>", response_body)
        self.assertIn(b"<div>AQ</div>", response_body)

    def test_position_lookup_failure_still_renders_page_with_forecast_error(self):
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4097, "measurement_value": 20, "time": "2024-01-01T00:00:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.object(endpoint, "get_device_position", side_effect=common.ApiError(502, "no position")), \
             mock.patch.object(endpoint, "get_device_name", return_value=None), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertIn(b"Forecast unavailable", response_body)
        self.assertIn(b"no position", response_body)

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
