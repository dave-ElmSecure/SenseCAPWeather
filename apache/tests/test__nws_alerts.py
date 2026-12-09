"""Tests for apache/cgi-bin/_nws_alerts.py.

Covers the request URL, reflow() of NWS's hard-wrapped text,
normalize_alerts()' filtering (cancellations, ended alerts, duplicates,
malformed features), field mapping and severity/start-time ordering, the
HTML rendering (escaping, severity classes, sections), and
build_alerts_html()'s handling of an unknown position, out-of-coverage
(HTTP 400) and other NWS failures. Also checks both pages place the alerts.
"""
import datetime
import unittest
from unittest import mock

import testutil  # noqa: F401

import _nws_alerts as alerts
from _common import ApiError

#: Fixed "now" for every test: 2026-12-08 20:00 UTC.
NOW = datetime.datetime(2026, 12, 8, 20, 0, tzinfo=datetime.timezone.utc)


def feature(**props):
    """Returns one GeoJSON alert feature with sensible defaults, overridden by `props`."""
    base = {
        "id": "urn:oid:1", "event": "Wind Advisory", "headline": "Wind Advisory issued December 8",
        "severity": "Moderate", "urgency": "Expected", "certainty": "Likely", "messageType": "Alert",
        "onset": "2026-12-08T22:00:00+00:00", "ends": "2026-12-09T06:00:00+00:00",
        "expires": "2026-12-09T04:00:00+00:00", "senderName": "NWS Seattle WA",
        "areaDesc": "Western Whatcom County", "description": "* WHAT...South winds 25 to\n35 mph.\n\n* WHERE...Lowlands.",
        "instruction": "Use extra caution\nwhen driving.",
    }
    base.update(props)
    return {"properties": base}


class UrlAndReflowTests(unittest.TestCase):
    """Unit tests for alerts_url() and reflow()."""

    def test_url_rounds_point_and_requests_actual_alerts(self):
        """The point is rounded to 4 decimals and only actual (not test/exercise) alerts are asked for."""
        url = alerts.alerts_url(47.123456, -122.987654)
        self.assertEqual(url, "https://api.weather.gov/alerts/active?point=47.1235%2C-122.9877&status=actual")

    def test_reflow_joins_wrapped_lines_and_keeps_paragraphs(self):
        """Single line breaks become spaces; blank-line paragraph breaks survive as exactly one blank line."""
        text = "Line one\r\ncontinues  here.\n\n\n\nSecond   paragraph\nends."
        self.assertEqual(alerts.reflow(text), "Line one continues here.\n\nSecond paragraph ends.")

    def test_reflow_empty(self):
        """None and empty text reflow to ""."""
        self.assertEqual(alerts.reflow(None), "")
        self.assertEqual(alerts.reflow(""), "")


class NormalizeAlertsTests(unittest.TestCase):
    """Unit tests for normalize_alerts()."""

    def test_maps_fields(self):
        """Every display field comes from the documented NWS property, with text re-flowed."""
        [alert] = alerts.normalize_alerts({"features": [feature()]}, now=NOW)
        self.assertEqual(alert["event"], "Wind Advisory")
        self.assertEqual(alert["severity"], "Moderate")
        self.assertEqual(alert["sender"], "NWS Seattle WA")
        self.assertEqual(alert["area"], "Western Whatcom County")
        self.assertEqual(alert["starts"], datetime.datetime(2026, 12, 8, 22, tzinfo=datetime.timezone.utc))
        self.assertEqual(alert["ends"], datetime.datetime(2026, 12, 9, 6, tzinfo=datetime.timezone.utc))
        self.assertEqual(alert["description"], "* WHAT...South winds 25 to 35 mph.\n\n* WHERE...Lowlands.")
        self.assertEqual(alert["instruction"], "Use extra caution when driving.")

    def test_falls_back_to_effective_and_expires(self):
        """Without onset/ends, effective and expires are used instead."""
        [alert] = alerts.normalize_alerts({"features": [feature(
            onset=None, effective="2026-12-08T19:00:00+00:00", ends=None)]}, now=NOW)
        self.assertEqual(alert["starts"].hour, 19)
        self.assertEqual(alert["ends"], datetime.datetime(2026, 12, 9, 4, tzinfo=datetime.timezone.utc))

    def test_drops_cancelled_ended_duplicate_and_malformed(self):
        """Cancellations, alerts already ended, repeats and junk features are all left out."""
        data = {"features": [
            feature(),
            feature(id="urn:oid:2"),  # same event + headline: a duplicate
            feature(event="Flood Watch", messageType="Cancel"),
            feature(event="Frost Advisory", ends="2026-12-08T19:59:00+00:00"),
            feature(event=""),
            None, {}, {"properties": "nonsense"},
        ]}
        self.assertEqual([a["event"] for a in alerts.normalize_alerts(data, now=NOW)], ["Wind Advisory"])

    def test_sorts_by_severity_then_start(self):
        """Most severe first; within a severity, earliest start first; unknown severities last."""
        data = {"features": [
            feature(event="B Minor", headline="1", severity="Minor"),
            feature(event="Late Severe", headline="2", severity="Severe", onset="2026-12-09T01:00:00+00:00"),
            feature(event="Odd", headline="3", severity="Bogus"),
            feature(event="Early Severe", headline="4", severity="Severe", onset="2026-12-08T21:00:00+00:00"),
            feature(event="Extreme", headline="5", severity="Extreme"),
        ]}
        events = [a["event"] for a in alerts.normalize_alerts(data, now=NOW)]
        self.assertEqual(events, ["Extreme", "Early Severe", "Late Severe", "B Minor", "Odd"])
        self.assertEqual(alerts.normalize_alerts(data, now=NOW)[-1]["severity"], "Unknown")

    def test_malformed_body_yields_no_alerts(self):
        """Anything that isn't a FeatureCollection gives an empty list rather than an error."""
        for body in (None, [], {}, {"features": None}, "x"):
            with self.subTest(body=body):
                self.assertEqual(alerts.normalize_alerts(body, now=NOW), [])


class RenderTests(unittest.TestCase):
    """Unit tests for render_alerts_html() and build_alerts_html()."""

    def test_no_alerts_renders_nothing(self):
        """An empty list renders as ""."""
        self.assertEqual(alerts.render_alerts_html([], "UTC"), "")

    def test_renders_escaped_banner_with_severity_class_and_sections(self):
        """Each alert is a <details> with its severity class, end time, and escaped detail sections."""
        [alert] = alerts.normalize_alerts({"features": [feature(event="Wind <Advisory>", severity="Severe")]}, now=NOW)
        rendered = alerts.render_alerts_html([alert], "America/Los_Angeles")
        self.assertIn('class="nws-alert alert-severe"', rendered)
        self.assertIn("Wind &lt;Advisory&gt;", rendered)
        self.assertIn("until Tue Dec 8, 22:00 PST", rendered)
        self.assertIn("<h4>What to do</h4><p>Use extra caution when driving.</p>", rendered)
        self.assertIn("Area: Western Whatcom County", rendered)
        self.assertIn("Issued by NWS Seattle WA", rendered)

    def test_build_without_position_renders_nothing(self):
        """No position means no request and no section."""
        with mock.patch.object(alerts, "get_active_alerts") as fetch:
            self.assertEqual(alerts.build_alerts_html(None, None, "UTC"), "")
        fetch.assert_not_called()

    def test_build_outside_coverage_renders_nothing(self):
        """NWS's HTTP 400 for a point outside its coverage just means no alerts section."""
        with mock.patch.object(alerts, "get_active_alerts", side_effect=ApiError(400, "out of bounds")):
            self.assertEqual(alerts.build_alerts_html(51.5, -0.1, "UTC"), "")

    def test_build_failure_says_alerts_could_not_be_checked(self):
        """Any other failure shows a note, so a missing banner isn't read as "no alerts"."""
        with mock.patch.object(alerts, "get_active_alerts", side_effect=ApiError(502, "Could not reach")):
            rendered = alerts.build_alerts_html(47.6, -122.3, "UTC")
        self.assertIn('class="alert-error"', rendered)
        self.assertIn("Could not reach", rendered)

    def test_build_success_renders_alerts(self):
        """A successful fetch renders the banners."""
        with mock.patch.object(alerts, "_fetch_json", return_value={"features": [feature()]}):
            rendered = alerts.build_alerts_html(47.6, -122.3, "UTC", now=NOW)
        self.assertIn("Wind Advisory", rendered)


class PagePlacementTests(unittest.TestCase):
    """Both pages show the alerts above the readings."""

    def test_current_weather_places_alerts_above_tiles(self):
        """current_weather.render_page puts alerts_html before the tile grid."""
        import current_weather
        readings = [{"label": "Temperature", "display": "1 °C", "time": "2026-12-08T20:00:00Z",
                     "measurement_id": "4097", "value": 1}]
        with mock.patch.object(current_weather, "render_tile", return_value="<TILE>"):
            page = current_weather.render_page(readings, alerts_html="<ALERTS>", units={
                "temperature": "celsius", "pressure": "hPa", "speed": "m/s"})
        self.assertLess(page.index("<ALERTS>"), page.index("<TILE>"))

    def test_text_page_places_alerts_above_table(self):
        """current_weather_txt.render_page puts alerts_html before the readings table."""
        import current_weather_txt
        readings = [{"label": "Temperature", "display": "1 °C", "time": "2026-12-08T20:00:00Z"}]
        page = current_weather_txt.render_page(readings, alerts_html="<ALERTS>")
        self.assertLess(page.index("<ALERTS>"), page.index("<table>"))


if __name__ == "__main__":
    unittest.main()
