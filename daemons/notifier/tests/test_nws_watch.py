"""Tests for daemons/notifier/src/nws_watch.py.

Covers alerts_url(), reflow(), normalize()'s filtering and ordering (the
same cases as apache/tests/test__nws_alerts.py), plan()'s new / update /
ended logic, record_sent(), the notification text, and fetch()'s handling
of 200, the out-of-coverage 400, other statuses and transport failures.
"""
import json
import unittest
from unittest import mock

import testutil  # noqa: F401

import http_client
import nws_watch

#: Fixed "now": 2026-12-08 20:00 UTC, epoch seconds.
NOW = 1796760000.0


def feature(**overrides):
    """One alert feature, with defaults overridden by keyword (None removes the key)."""
    props = {
        "id": "urn:oid:1", "event": "Wind Advisory", "headline": "Wind Advisory issued December 8",
        "severity": "Moderate", "messageType": "Alert",
        "onset": "2026-12-08T22:00:00+00:00", "ends": "2026-12-09T06:00:00+00:00",
        "expires": "2026-12-09T04:00:00+00:00", "areaDesc": "Western Whatcom County",
        "description": "* WHAT...South winds 25 to\n35 mph.", "instruction": "Use extra caution\nwhen driving.",
    }
    for key, value in overrides.items():
        if value is None:
            props.pop(key, None)
        else:
            props[key] = value
    return {"properties": props}


class NormalizeTests(unittest.TestCase):
    """alerts_url(), reflow() and normalize()."""

    def test_alerts_url_rounds_point(self):
        """The URL asks for actual alerts at the point rounded to 4 places."""
        self.assertEqual(nws_watch.alerts_url(47.123456, -122.987654),
                         "https://api.weather.gov/alerts/active?point=47.1235%2C-122.9877&status=actual")

    def test_reflow(self):
        """Wrapped lines join; blank (even whitespace-only) lines separate paragraphs."""
        self.assertEqual(nws_watch.reflow("Line one\r\ncontinues  here.\n\n\n\nSecond   paragraph\nends."),
                         "Line one continues here.\n\nSecond paragraph ends.")
        self.assertEqual(nws_watch.reflow("a\n \nb\tc"), "a\n\nb c")
        self.assertEqual(nws_watch.reflow(None), "")

    def test_maps_fields(self):
        """Fields come from the documented properties, with text re-flowed."""
        alert = nws_watch.normalize({"features": [feature(references=[{"identifier": "urn:oid:0"}])]}, NOW)[0]
        self.assertEqual(alert["event"], "Wind Advisory")
        self.assertEqual(alert["severity"], "Moderate")
        self.assertEqual(alert["ends"], NOW + 10 * 3600)
        self.assertEqual(alert["description"], "* WHAT...South winds 25 to 35 mph.")
        self.assertEqual(alert["instruction"], "Use extra caution when driving.")
        self.assertEqual(alert["references"], ["urn:oid:0"])

    def test_drops_cancelled_ended_duplicate_and_malformed(self):
        """Cancellations, ended alerts, repeats and junk are left out."""
        alerts = nws_watch.normalize({"features": [
            feature(), feature(id="urn:oid:2"),
            feature(event="Flood Watch", messageType="Cancel"),
            feature(event="Frost Advisory", ends="2026-12-08T19:59:00+00:00"),
            feature(event=""), None, {}, {"properties": "nonsense"},
        ]}, NOW)
        self.assertEqual([a["event"] for a in alerts], ["Wind Advisory"])

    def test_sorts_by_severity_then_start(self):
        """Most severe first, then earliest start; unrecognized severity ranks Unknown."""
        alerts = nws_watch.normalize({"features": [
            feature(event="B Minor", headline="1", severity="Minor"),
            feature(event="Late Severe", headline="2", severity="Severe", onset="2026-12-09T01:00:00+00:00"),
            feature(event="Odd", headline="3", severity="Bogus"),
            feature(event="Early Severe", headline="4", severity="Severe", onset="2026-12-08T21:00:00+00:00"),
            feature(event="Extreme", headline="5", severity="Extreme"),
        ]}, NOW)
        self.assertEqual([a["event"] for a in alerts], ["Extreme", "Early Severe", "Late Severe", "B Minor", "Odd"])

    def test_malformed_body_is_empty(self):
        """Anything but a FeatureCollection gives no alerts."""
        for body in (None, [], {}, {"features": None}):
            self.assertEqual(nws_watch.normalize(body, NOW), [])


class PlanTests(unittest.TestCase):
    """plan(), record_sent() and the notification text."""

    def alert(self, **overrides):
        """One normalized alert."""
        return nws_watch.normalize({"features": [feature(**overrides)]}, NOW)[0]

    def test_new_alert_is_announced_once(self):
        """An unseen alert is announced; once recorded, it isn't again."""
        alert = self.alert(severity="Severe")
        notes, state = nws_watch.plan({}, [alert], True)
        self.assertEqual([(n["kind"], n["title"], n["priority"]) for n in notes],
                         [("new", "NWS: Wind Advisory", "high")])
        self.assertIn("Until ", notes[0]["message"])
        self.assertIn("Use extra caution when driving.", notes[0]["message"])
        nws_watch.record_sent(state, notes[0])
        self.assertEqual(state, {"sent": {"urn:oid:1": {"event": "Wind Advisory", "ends": alert["ends"]}}})
        self.assertEqual(nws_watch.plan(state, [alert], True)[0], [])

    def test_update_of_announced_alert_is_silent(self):
        """An NWS update referencing an announced alert takes its place without a notification."""
        state = {"sent": {"urn:oid:1": {"event": "Wind Advisory", "ends": 1.0}}}
        update = self.alert(id="urn:oid:2", headline="extended", references=[{"identifier": "urn:oid:1"}])
        notes, new_state = nws_watch.plan(state, [update], True)
        self.assertEqual(notes, [])
        self.assertEqual(list(new_state["sent"]), ["urn:oid:2"])

    def test_ended_alert_is_announced_then_forgotten(self):
        """An announced alert no longer in force gets an "ended" notice, and is dropped once that's sent."""
        state = {"sent": {"urn:oid:1": {"event": "Wind Advisory", "ends": 1.0}}}
        notes, new_state = nws_watch.plan(state, [], True)
        self.assertEqual([(n["kind"], n["title"]) for n in notes], [("ended", "NWS: Wind Advisory ended")])
        self.assertIn("urn:oid:1", new_state["sent"])  # kept until the notice is delivered
        nws_watch.record_sent(new_state, notes[0])
        self.assertEqual(new_state, {"sent": {}})

    def test_ended_without_notices_is_just_forgotten(self):
        """With ended notices off, an ended alert is dropped silently."""
        notes, new_state = nws_watch.plan({"sent": {"x": {"event": "E", "ends": None}}}, [], False)
        self.assertEqual((notes, new_state), ([], {"sent": {}}))

    def test_long_text_is_truncated(self):
        """The message never exceeds MAX_MESSAGE_CHARS."""
        note = nws_watch.new_alert_note(self.alert(instruction="word " * 2000))
        self.assertLessEqual(len(note["message"]), nws_watch.MAX_MESSAGE_CHARS)
        self.assertTrue(note["message"].endswith("…"))


class FetchTests(unittest.TestCase):
    """fetch(), against a patched http_client.logged_request."""

    CFG = {"nws_latitude": 47.6, "nws_longitude": -122.3}

    def fetch(self, result):
        """Runs fetch() with logged_request returning or raising `result`; returns (alerts, request)."""
        with mock.patch.object(http_client, "logged_request") as logged:
            if isinstance(result, Exception):
                logged.side_effect = result
            else:
                logged.return_value = result
            alerts = nws_watch.fetch(self.CFG, mock.Mock(), mock.Mock(), NOW)
        return alerts, logged.call_args[0][0]

    def test_ok_parses_and_sends_headers(self):
        """A 200 is normalized; the request has NWS's User-Agent and the GeoJSON Accept header."""
        alerts, request = self.fetch((200, json.dumps({"features": [feature()]}).encode()))
        self.assertEqual([a["event"] for a in alerts], ["Wind Advisory"])
        self.assertIn("SenseCAP", request.get_header("User-agent"))
        self.assertEqual(request.get_header("Accept"), "application/geo+json")

    def test_out_of_coverage_is_empty(self):
        """NWS's 400 for a point it doesn't cover means no alerts."""
        self.assertEqual(self.fetch((400, b'{"detail": "out of bounds"}'))[0], [])

    def test_errors_raise_fetch_error(self):
        """Another status, a non-JSON body, or a transport failure raise FetchError."""
        for result in ((503, b""), (200, b"<html>"), http_client.RequestFailed("down")):
            with self.subTest(result=result), self.assertRaises(nws_watch.FetchError):
                self.fetch(result)


if __name__ == "__main__":
    unittest.main()
