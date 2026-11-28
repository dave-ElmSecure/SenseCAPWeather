"""Tests for apache/cgi-bin/current_weather.py.

Covers render_tile()'s per-measurement special cases (wind-direction
compass, UV risk badge) and HTML escaping, render_air_quality_tile()'s
missing-position/failure/success paths, render_hour_card()/
render_day_card()'s field rendering and nearby-AQI lookup,
render_forecast_section()'s error-degradation behavior, render_page()'s
composition of the tile/forecast/air-quality HTML and JSON-embedding of
device_eui, and main()'s end-to-end success/degraded/config-failure paths.
"""
import os
import unittest
from unittest import mock

import testutil  # noqa: F401

import _common as common
import current_weather as endpoint

# Matches _unit_preferences.py's defaults — used wherever a test needs a
# units dict but its own behavior (not the conversion math) is what's
# under test.
DEFAULT_UNITS = {"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"}


class RenderTileTests(unittest.TestCase):
    """Unit tests for current_weather.render_tile()."""

    def test_wind_direction_shows_compass_sub_label(self):
        """Wind Direction (4104) must show a compass-point sub-label derived from its degree value."""
        reading = {"measurement_id": "4104", "label": "Wind Direction", "value": 90, "display": "90 °"}
        html = endpoint.render_tile(reading)
        self.assertIn('tile-sub">E<', html)

    def test_wind_direction_with_unparseable_value_omits_sub(self):
        """Wind Direction with a non-numeric value must omit the compass sub-label entirely."""
        reading = {"measurement_id": "4104", "label": "Wind Direction", "value": None, "display": "— °"}
        html = endpoint.render_tile(reading)
        self.assertNotIn("tile-sub", html)

    def test_uv_index_adds_risk_badge(self):
        """UV Index (4190) must add a risk-tier badge matching its value's tier."""
        reading = {"measurement_id": "4190", "label": "UV Index", "value": 9, "display": "9"}
        html = endpoint.render_tile(reading)
        self.assertIn('badge critical', html)
        self.assertIn("Very High", html)

    def test_generic_measurement_has_no_extra_or_sub(self):
        """A measurement with no special-case handling must render with neither a sub-label nor a badge."""
        reading = {"measurement_id": "4098", "label": "Air Humidity", "value": 55, "display": "55 %"}
        html = endpoint.render_tile(reading)
        self.assertNotIn("tile-sub", html)
        self.assertNotIn("badge", html)

    def test_extremes_display_renders_low_high_line(self):
        """A reading carrying "extremes_display" must render its escaped 24-hour low/high line."""
        reading = {
            "measurement_id": "4097", "label": "Air Temperature", "value": 20, "display": "68 °F",
            "extremes_display": ("61.2 °F", "<75 °F>"),
        }
        html = endpoint.render_tile(reading)
        self.assertIn('class="tile-extremes"', html)
        self.assertIn("&darr; 61.2 °F", html)
        self.assertIn("&uarr; &lt;75 °F&gt;", html)

    def test_no_extremes_display_omits_line(self):
        """A reading without "extremes_display" (e.g. Wind Direction, or a failed fetch) must have no low/high line."""
        reading = {"measurement_id": "4098", "label": "Air Humidity", "value": 55, "display": "55 %"}
        self.assertNotIn("tile-extremes", endpoint.render_tile(reading))

    def test_label_and_value_are_escaped(self):
        """A reading's label/display containing HTML-significant characters must be escaped in the output."""
        reading = {"measurement_id": "9999", "label": "<x>", "value": 1, "display": "<y>"}
        html = endpoint.render_tile(reading)
        self.assertIn("&lt;x&gt;", html)
        self.assertIn("&lt;y&gt;", html)


class RenderAirQualityTileTests(unittest.TestCase):
    """Unit tests for current_weather.render_air_quality_tile()."""

    def test_missing_position_renders_nothing(self):
        """With no lat/lon, the function must return "" (no tile) rather than attempting a fetch."""
        self.assertEqual(endpoint.render_air_quality_tile(None, None), "")

    def test_open_meteo_failure_renders_nothing(self):
        """A failed Open-Meteo fetch must return "" (no tile) rather than raising or showing an error."""
        with mock.patch.object(endpoint, "get_air_quality", side_effect=RuntimeError("down")):
            self.assertEqual(endpoint.render_air_quality_tile(1.0, 2.0), "")

    def test_successful_fetch_renders_tile_with_badge(self):
        """A successful fetch must render the tile with its severity badge, PM2.5 sub-line, and 24-hour AQI low/high."""
        history = {"label": "Air Quality", "unit": "AQI", "points": [[1, 30.4], [2, 47.6], [3, 42]]}
        with mock.patch.object(endpoint, "get_air_quality", return_value={"aqi": 42, "pm2_5": 5.5, "pm10": 10}), \
             mock.patch.object(endpoint, "get_air_quality_history", return_value=history):
            html = endpoint.render_air_quality_tile(1.0, 2.0)
        self.assertIn("Air Quality", html)
        self.assertIn('badge good', html)
        self.assertIn("PM2.5 5.5", html)
        self.assertIn("&darr; 30", html)
        self.assertIn("&uarr; 48", html)

    def test_history_failure_still_renders_tile_without_extremes(self):
        """A failed 24-hour history fetch must keep the tile, just without its low/high line."""
        with mock.patch.object(endpoint, "get_air_quality", return_value={"aqi": 42, "pm2_5": 5.5, "pm10": 10}), \
             mock.patch.object(endpoint, "get_air_quality_history", side_effect=RuntimeError("down")):
            html = endpoint.render_air_quality_tile(1.0, 2.0)
        self.assertIn("Air Quality", html)
        self.assertNotIn("tile-extremes", html)

    def test_missing_pm25_omits_sub_line(self):
        """A response with no PM2.5 value must omit the sub-line entirely."""
        with mock.patch.object(endpoint, "get_air_quality", return_value={"aqi": 42, "pm2_5": None, "pm10": None}), \
             mock.patch.object(endpoint, "get_air_quality_history", side_effect=RuntimeError("down")):
            html = endpoint.render_air_quality_tile(1.0, 2.0)
        self.assertNotIn("tile-sub", html)


class AddDailySummaryDisplayTests(unittest.TestCase):
    """Unit tests for current_weather.add_daily_summary_display()."""

    def test_formats_ranges_like_the_tile_value(self):
        """Each reading with a range must get a (low, high) pair formatted in the chosen units; others are left alone."""
        readings = [
            {"measurement_id": "4097", "unit": "°C"},
            {"measurement_id": "4113", "unit": "mm/hour"},
            {"measurement_id": "4104", "unit": "°"},
        ]
        extremes = {"4097": [0.0, 100.0], "4113": [0.0, 1.524]}
        with mock.patch.object(endpoint, "fetch_daily_summary", return_value={"extremes": extremes, "trends": {}}):
            endpoint.add_daily_summary_display(readings, {}, "EUI", DEFAULT_UNITS)
        self.assertEqual(readings[0]["extremes_display"], ("32 °F", "212 °F"))
        self.assertEqual(readings[1]["extremes_display"], ("0.0 mm/hour", "1.5 mm/hour"))
        self.assertNotIn("extremes_display", readings[2])

    def test_fetch_failure_leaves_readings_untouched(self):
        """A failed fetch must not raise, and must add no low/high to any reading."""
        readings = [{"measurement_id": "4097", "unit": "°C"}]
        with mock.patch.object(endpoint, "fetch_daily_summary", side_effect=common.ApiError(502, "down")):
            endpoint.add_daily_summary_display(readings, {}, "EUI", DEFAULT_UNITS)
        self.assertNotIn("extremes_display", readings[0])
        self.assertNotIn("trend_display", readings[0])

    def test_attaches_trend_direction_and_text(self):
        """A reading with a trend must get (direction, text) in the chosen units."""
        readings = [{"measurement_id": "4101", "unit": "Pa"}]
        summary = {"extremes": {}, "trends": {"4101": [101000.0, 100800.0]}}
        units = dict(DEFAULT_UNITS, pressure="hPa")
        with mock.patch.object(endpoint, "fetch_daily_summary", return_value=summary):
            endpoint.add_daily_summary_display(readings, {}, "EUI", units)
        self.assertEqual(readings[0]["trend_display"], ("falling", "\u22122.0 hPa in 3h"))


class FeelsLikeAndWarningsRenderTests(unittest.TestCase):
    """Unit tests for add_feels_like_display(), render_tile()'s new lines, and the warning banner."""

    def test_feels_like_attached_to_air_temperature_only(self):
        """Cold and windy readings must give the 4097 reading a feels-like string in the chosen unit."""
        readings = [
            {"measurement_id": "4097", "unit": "°C", "value": -10},
            {"measurement_id": "4098", "unit": "%", "value": 80},
            {"measurement_id": "4105", "unit": "m/s", "value": 10},
        ]
        endpoint.add_feels_like_display(readings, dict(DEFAULT_UNITS, temperature="celsius"))
        self.assertEqual(readings[0]["feels_like_display"], "-20.3 °C")
        self.assertNotIn("feels_like_display", readings[2])

    def test_tile_renders_trend_and_feels_like_lines(self):
        """render_tile must include the trend arrow/text and the feels-like line when present."""
        html = endpoint.render_tile({
            "measurement_id": "4097", "label": "Air Temperature", "unit": "°C", "value": 30, "display": "30 °C",
            "time": "t", "trend_display": ("rising", "+1.2 °C in 3h"), "feels_like_display": "33.1 °C",
        })
        self.assertIn('class="tile-trend"', html)
        self.assertIn("\u2197 +1.2 °C in 3h", html)
        self.assertIn("Feels like 33.1 °C", html)

    def test_station_warning_banner(self):
        """Warnings must render one paragraph each; none must render nothing."""
        self.assertEqual(endpoint.render_station_warnings([], 0, ""), "")
        html = endpoint.render_station_warnings(
            [{"kind": "stale", "since_ms": 0}, {"kind": "battery_low", "percent": 9}], 3_600_000, "Jan 1"
        )
        self.assertIn("No new readings from the station since Jan 1 (1 hr, 0 min ago).", html)
        self.assertIn("battery is low (9%)", html)


class RenderHourCardTests(unittest.TestCase):
    """Unit tests for current_weather.render_hour_card()."""

    def test_renders_temperature_and_pop(self):
        """A card with a temperature and precipitation probability must show both."""
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": 72, "unit": "F",
                "icon_key": "sun", "short_forecast": "Sunny", "pop": 20,
                "wind_speed": None, "wind_direction": None, "wind_gust": None}
        html = endpoint.render_hour_card(hour, "UTC", {})
        self.assertIn("72°F", html)
        self.assertIn("20%", html)

    def test_missing_temperature_shows_dash(self):
        """A missing temperature must render as "—", and a missing/zero pop must omit the pop line."""
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": None, "unit": "F",
                 "icon_key": "sun", "short_forecast": "Sunny", "pop": None,
                 "wind_speed": None, "wind_direction": None, "wind_gust": None}
        html = endpoint.render_hour_card(hour, "UTC", {})
        self.assertIn(">—<", html)
        self.assertNotIn("h-pop", html)

    def test_nearby_aqi_is_shown(self):
        """An hourly AQI value close enough to this period's time must render as an "AQI <value>" line."""
        epoch_ms = endpoint._nws_time_to_epoch_ms("2024-01-01T12:00:00+00:00")
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": 72, "unit": "F",
                "icon_key": "sun", "short_forecast": "Sunny", "pop": None,
                "wind_speed": None, "wind_direction": None, "wind_gust": None}
        html = endpoint.render_hour_card(hour, "UTC", {epoch_ms: 40})
        self.assertIn("AQI 40", html)

    def test_wind_speed_and_direction_are_shown(self):
        """A card with wind speed/direction must show them combined as "<direction> <speed>"."""
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": 72, "unit": "F",
                "icon_key": "sun", "short_forecast": "Sunny", "pop": None,
                "wind_speed": "10 mph", "wind_direction": "NW", "wind_gust": None}
        html = endpoint.render_hour_card(hour, "UTC", {})
        self.assertIn('<div class="h-wind">NW 10 mph</div>', html)
        self.assertNotIn("h-gust", html)

    def test_wind_gust_is_shown_when_present(self):
        """A card with a wind gust must show a "G <gust>" line."""
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": 72, "unit": "F",
                "icon_key": "sun", "short_forecast": "Sunny", "pop": None,
                "wind_speed": "10 mph", "wind_direction": "NW", "wind_gust": "25 mph"}
        html = endpoint.render_hour_card(hour, "UTC", {})
        self.assertIn('<div class="h-gust">G 25 mph</div>', html)

    def test_missing_wind_speed_omits_wind_line(self):
        """No wind_speed must omit the wind line entirely (even if direction is somehow set)."""
        hour = {"time": "2024-01-01T12:00:00+00:00", "temperature": 72, "unit": "F",
                "icon_key": "sun", "short_forecast": "Sunny", "pop": None,
                "wind_speed": None, "wind_direction": "NW", "wind_gust": None}
        html = endpoint.render_hour_card(hour, "UTC", {})
        self.assertNotIn("h-wind", html)


class RenderDayCardTests(unittest.TestCase):
    """Unit tests for current_weather.render_day_card()."""

    def test_renders_high_low_and_description(self):
        """A card with high/low temperatures and a description must show all three."""
        day = {"date": "2024-01-01T06:00:00+00:00", "high": 75, "low": 55, "unit": "F",
               "icon_key": "sun", "short_forecast": "Sunny",
               "wind_speed": None, "wind_direction": None, "wind_gust": None}
        html = endpoint.render_day_card(day, "UTC", {})
        self.assertIn("75°", html)
        self.assertIn("55°", html)
        self.assertIn("Sunny", html)

    def test_missing_high_low_shows_dash(self):
        """A missing high/low value must render as "—"."""
        day = {"date": "2024-01-01T06:00:00+00:00", "high": None, "low": None, "unit": "F",
               "icon_key": "moon", "short_forecast": "",
               "wind_speed": None, "wind_direction": None, "wind_gust": None}
        html = endpoint.render_day_card(day, "UTC", {})
        self.assertIn(">—<", html)

    def test_matching_daily_aqi_adds_badge(self):
        """A daily-max AQI value for this card's local date must render as an "AQI <value>" severity badge."""
        day = {"date": "2024-01-01T06:00:00+00:00", "high": 75, "low": 55, "unit": "F",
               "icon_key": "sun", "short_forecast": "Sunny",
               "wind_speed": None, "wind_direction": None, "wind_gust": None}
        html = endpoint.render_day_card(day, "UTC", {"2024-01-01": 120})
        self.assertIn("AQI 120", html)
        self.assertIn("badge serious", html)

    def test_wind_speed_and_gust_are_shown(self):
        """A card with wind speed/direction/gust must show a wind line and a "Gusts <gust>" line."""
        day = {"date": "2024-01-01T06:00:00+00:00", "high": 75, "low": 55, "unit": "F",
               "icon_key": "sun", "short_forecast": "Sunny",
               "wind_speed": "10 mph", "wind_direction": "NW", "wind_gust": "25 mph"}
        html = endpoint.render_day_card(day, "UTC", {})
        self.assertIn('<div class="d-wind">NW 10 mph</div>', html)
        self.assertIn('<div class="d-gust">Gusts 25 mph</div>', html)

    def test_missing_wind_speed_omits_wind_line(self):
        """No wind_speed must omit both the wind and gust lines."""
        day = {"date": "2024-01-01T06:00:00+00:00", "high": 75, "low": 55, "unit": "F",
               "icon_key": "sun", "short_forecast": "Sunny",
               "wind_speed": None, "wind_direction": None, "wind_gust": None}
        html = endpoint.render_day_card(day, "UTC", {})
        self.assertNotIn("d-wind", html)
        self.assertNotIn("d-gust", html)


class RenderForecastSectionTests(unittest.TestCase):
    """Unit tests for current_weather.render_forecast_section()."""

    def test_no_position_shows_unavailable_message(self):
        """With no lat/lon, the section must show "Forecast unavailable" with the supplied position_error message."""
        html = endpoint.render_forecast_section(None, None, "UTC", DEFAULT_UNITS, position_error="no position on file")
        self.assertIn("Forecast unavailable", html)
        self.assertIn("no position on file", html)

    def test_nws_failure_shows_unavailable_message(self):
        """An NWS fetch failure must show "Forecast unavailable" with that failure's message, rather than raising."""
        with mock.patch.object(endpoint, "get_hourly_forecast", side_effect=common.ApiError(502, "NWS down")):
            html = endpoint.render_forecast_section(1.0, 2.0, "UTC", DEFAULT_UNITS)
        self.assertIn("Forecast unavailable", html)
        self.assertIn("NWS down", html)

    def test_successful_forecast_renders_sections(self):
        """A successful fetch must render both the "24-Hour Forecast" and "7-Day Forecast" sections."""
        hourly = [{"time": "2024-01-01T12:00:00+00:00", "temperature": 70, "unit": "F",
                    "icon_key": "sun", "short_forecast": "Sunny", "pop": None}]
        daily = [{"date": "2024-01-01T06:00:00+00:00", "high": 75, "low": 55, "unit": "F",
                   "icon_key": "sun", "short_forecast": "Sunny"}]
        with mock.patch.object(endpoint, "get_hourly_forecast", return_value=hourly), \
             mock.patch.object(endpoint, "get_daily_forecast", return_value=daily), \
             mock.patch.object(endpoint, "get_air_quality_forecast", return_value={"hourly": {}, "daily": {}}):
            html = endpoint.render_forecast_section(1.0, 2.0, "UTC", DEFAULT_UNITS)
        self.assertIn("24-Hour Forecast", html)
        self.assertIn("7-Day Forecast", html)

    def test_aqi_forecast_failure_does_not_break_nws_forecast(self):
        """A failed AQI-forecast fetch must not prevent the NWS forecast sections from rendering."""
        hourly = [{"time": "2024-01-01T12:00:00+00:00", "temperature": 70, "unit": "F",
                    "icon_key": "sun", "short_forecast": "Sunny", "pop": None}]
        with mock.patch.object(endpoint, "get_hourly_forecast", return_value=hourly), \
             mock.patch.object(endpoint, "get_daily_forecast", return_value=[]), \
             mock.patch.object(endpoint, "get_air_quality_forecast", side_effect=RuntimeError("down")):
            html = endpoint.render_forecast_section(1.0, 2.0, "UTC", DEFAULT_UNITS)
        self.assertIn("24-Hour Forecast", html)


class RenderUnitsRowTests(unittest.TestCase):
    """Unit tests for current_weather.render_units_row()."""

    def test_current_choice_is_marked_selected(self):
        """Each category's currently-selected unit must get the `selected` attribute on its `<option>`, and no other option in that category."""
        html = endpoint.render_units_row({"temperature": "celsius", "pressure": "hPa", "speed": "kph"})
        self.assertIn('<option value="celsius" selected>', html)
        self.assertIn('<option value="hPa" selected>', html)
        self.assertIn('<option value="kph" selected>', html)
        # The non-selected options in the same categories must not carry it.
        self.assertIn('<option value="fahrenheit">', html)
        self.assertIn('<option value="inHg">', html)
        self.assertIn('<option value="knots">', html)

    def test_each_select_carries_its_cookie_name(self):
        """Each <select> must carry the data-unit-cookie name PAGE_TEMPLATE's script reads to know which cookie to set."""
        html = endpoint.render_units_row({"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"})
        self.assertIn('data-unit-cookie="unit_temperature"', html)
        self.assertIn('data-unit-cookie="unit_pressure"', html)
        self.assertIn('data-unit-cookie="unit_speed"', html)

    def test_options_are_sorted_alphabetically_by_label_case_insensitively(self):
        """Each <select>'s <option>s must appear in case-insensitive alphabetical order by label, not the order they're listed in this function's source."""
        html = endpoint.render_units_row({"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"})
        # Pressure: "hPa" < "inHg" < "mmHg" (label text == value text here).
        self.assertLess(html.index('value="hPa"'), html.index('value="inHg"'))
        self.assertLess(html.index('value="inHg"'), html.index('value="mmHg"'))
        # Wind Speed: labels "km/h" < "Knots" < "m/s" < "mph" < "Smoots/Fortnight (s/f)"
        # case-insensitively — a case-sensitive sort would wrongly put the
        # capitalized "Knots"/"Smoots..." labels ahead of every lowercase one.
        self.assertLess(html.index('value="kph"'), html.index('value="knots"'))
        self.assertLess(html.index('value="knots"'), html.index('value="metersPerSecond"'))
        self.assertLess(html.index('value="metersPerSecond"'), html.index('value="mph"'))
        self.assertLess(html.index('value="mph"'), html.index('value="smootsPerFortnight"'))


class RenderPageTests(unittest.TestCase):
    """Unit tests for current_weather.render_page()."""

    def test_error_shows_error_message(self):
        """An `error` message must appear in the rendered page."""
        html = endpoint.render_page([], error="boom")
        self.assertIn("boom", html)

    def test_unit_row_is_shown_even_on_error(self):
        """The unit picker is a global page control — it must render even when `error` is set."""
        html = endpoint.render_page([], error="boom", units={"temperature": "celsius", "pressure": "inHg", "speed": "knots"})
        self.assertIn('<option value="celsius" selected>', html)

    def test_omitted_units_falls_back_to_current_units(self):
        """Omitting `units` entirely must still render a valid unit row (via _unit_preferences.current_units()'s defaults), not raise."""
        html = endpoint.render_page([])
        self.assertIn('class="unit-row"', html)

    def test_no_readings_shows_placeholder(self):
        """An empty readings list with no error must show the "No readings available" placeholder."""
        html = endpoint.render_page([])
        self.assertIn("No readings available", html)

    def test_readings_include_air_quality_and_forecast_html(self):
        """Pre-rendered air-quality and forecast HTML must be embedded verbatim in the page."""
        readings = [{"measurement_id": "4098", "label": "Air Humidity", "value": 55, "display": "55 %", "time": "2024-01-01T00:00:00Z"}]
        html = endpoint.render_page(readings, air_quality_html="<div>AQ</div>", forecast_html="<div>FC</div>")
        self.assertIn("<div>AQ</div>", html)
        self.assertIn("<div>FC</div>", html)

    def test_device_eui_is_embedded_as_json(self):
        """The device_eui must be JSON-encoded (escaping special characters) when embedded in the page's inline script."""
        html = endpoint.render_page([], device_eui="ABC\"DEF")
        self.assertIn('"ABC\\"DEF"', html)


class MainTests(unittest.TestCase):
    """Unit tests for current_weather.main()."""

    def test_successful_run_renders_full_page(self):
        """A fully successful run must respond 200 with the device name and the (mocked) forecast/air-quality HTML embedded."""
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4097, "measurement_value": 20, "time": "2024-01-01T00:00:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.object(endpoint, "get_device_position", return_value=(1.0, 2.0)), \
             mock.patch.object(endpoint, "get_device_name", return_value="Backyard"), \
             mock.patch.object(endpoint, "fetch_daily_summary", return_value={"extremes": {"4097": [18.5, 22.0]}, "trends": {}}), \
             mock.patch.object(endpoint, "fetch_station_status", return_value={"online": True, "battery_low": True, "battery_percent": 12, "report_interval_minutes": 5}), \
             mock.patch.object(endpoint, "render_forecast_section", return_value="<div>FC</div>"), \
             mock.patch.object(endpoint, "render_air_quality_tile", return_value="<div>AQ</div>"), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, headers, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(b"Backyard", response_body)
        self.assertIn("&darr; 65.3 °F".encode("utf-8"), response_body)
        # The fixture's 2024 reading is long stale, and the mocked status reports a low battery.
        self.assertIn(b"No new readings from the station since", response_body)
        self.assertIn(b"battery is low (12%)", response_body)
        self.assertIn(b"<div>FC</div>", response_body)
        self.assertIn(b"<div>AQ</div>", response_body)

    def test_position_lookup_failure_still_renders_page_with_forecast_error(self):
        """A failed device-position lookup must not fail the whole page — readings still render, with the forecast section showing its own error."""
        body = (
            b'{"code": "0", "data": ['
            b'{"points": [{"measurement_id": 4097, "measurement_value": 20, "time": "2024-01-01T00:00:00Z"}]}'
            b"]}"
        )
        with mock.patch.object(common, "load_config", return_value=dict(testutil.FAKE_CONFIG)), \
             mock.patch("urllib.request.urlopen", return_value=testutil.fake_urlopen(200, body)), \
             mock.patch.object(endpoint, "get_device_position", side_effect=common.ApiError(502, "no position")), \
             mock.patch.object(endpoint, "get_device_name", return_value=None), \
             mock.patch.object(endpoint, "fetch_daily_summary", side_effect=common.ApiError(502, "down")), \
             mock.patch.object(endpoint, "fetch_station_status", side_effect=common.ApiError(502, "down")), \
             mock.patch.dict(os.environ, {"QUERY_STRING": "device_eui=X"}):
            raw = testutil.run_capturing_stdout(endpoint.main)
        status_line, _, response_body = testutil.split_response(raw)
        self.assertEqual(status_line, "Status: 200 OK")
        self.assertIn(b"Forecast unavailable", response_body)
        self.assertIn(b"no position", response_body)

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
