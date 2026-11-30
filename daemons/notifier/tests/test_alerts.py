"""Tests for daemons/notifier/src/alerts.py.

Covers evaluate()'s stale/offline/battery_low conditions (including the
no-data-file case and disabled alerts), format_duration(), and the
plan()/advance()/record_sent()/close_unannounced() cycle: a first alert,
no repeat, a reminder after remind_hours, a recovery notice, a failed
send being retried, and recovery notices switched off.
"""
import unittest

import testutil  # noqa: F401

import alerts

#: A config with every alert on, 30-minute staleness and 12-hour reminders.
CFG = {"stale_minutes": 30, "battery_alerts": True, "offline_alerts": True,
       "recovery_notices": True, "remind_hours": 12}

#: A fixed "now", epoch seconds.
NOW = 1_800_000_000.0


def envelope(age_seconds, **status):
    """A data-file envelope whose reading is `age_seconds` old, with an optional station_status."""
    result = {"timestamp_ms": int((NOW - age_seconds) * 1000), "station_status": None}
    if status:
        result["station_status"] = status
    return result


def run_check(state, env, now, cfg=CFG, deliver=True):
    """One notifier check: returns (notes, new_state), recording each note as sent if `deliver`."""
    current = alerts.evaluate(env, cfg, now, started_at=NOW - 10_000)
    notes = alerts.plan(state, current, cfg, now)
    new_state = alerts.advance(state, current, now)
    if deliver:
        for note in notes:
            alerts.record_sent(new_state, note, now)
    alerts.close_unannounced(new_state, cfg)
    return notes, new_state


class EvaluateTests(unittest.TestCase):
    """Unit tests for alerts.evaluate()."""

    def test_fresh_reading_is_not_stale(self):
        """A 5-minute-old reading leaves `stale` inactive."""
        self.assertFalse(alerts.evaluate(envelope(300), CFG, NOW, NOW)["stale"]["active"])

    def test_old_reading_is_stale(self):
        """A reading older than stale_minutes makes `stale` active."""
        current = alerts.evaluate(envelope(31 * 60), CFG, NOW, NOW)
        self.assertTrue(current["stale"]["active"])
        self.assertIn("31 min ago", current["stale"]["detail"])

    def test_missing_file_ages_from_daemon_start(self):
        """With no data file, staleness is measured from when the daemon started."""
        self.assertFalse(alerts.evaluate(None, CFG, NOW, started_at=NOW - 60)["stale"]["active"])
        self.assertTrue(alerts.evaluate(None, CFG, NOW, started_at=NOW - 3600)["stale"]["active"])

    def test_station_status_conditions(self):
        """station_status drives `offline` and `battery_low`, with the battery percentage in the detail."""
        current = alerts.evaluate(envelope(60, online=False, battery_low=True, battery_percent=9), CFG, NOW, NOW)
        self.assertTrue(current["offline"]["active"])
        self.assertTrue(current["battery_low"]["active"])
        self.assertIn("(9%)", current["battery_low"]["detail"])

    def test_no_station_status_means_no_status_conditions(self):
        """A data file from before the poller wrote station_status yields only `stale`."""
        self.assertEqual(set(alerts.evaluate(envelope(60), CFG, NOW, NOW)), {"stale"})

    def test_disabled_alerts_are_left_out(self):
        """battery_low = no / offline = no drop those conditions entirely."""
        cfg = dict(CFG, battery_alerts=False, offline_alerts=False)
        current = alerts.evaluate(envelope(60, online=False, battery_low=True), cfg, NOW, NOW)
        self.assertEqual(set(current), {"stale"})


class FormatDurationTests(unittest.TestCase):
    """Unit tests for alerts.format_duration()."""

    def test_units(self):
        """Minutes, hours+minutes, and days+hours, rounded down."""
        self.assertEqual(alerts.format_duration(59), "0 min")
        self.assertEqual(alerts.format_duration(52 * 60), "52 min")
        self.assertEqual(alerts.format_duration(3 * 3600), "3 h")
        self.assertEqual(alerts.format_duration(3 * 3600 + 5 * 60), "3 h 5 min")
        self.assertEqual(alerts.format_duration(2 * 86400 + 4 * 3600 + 59), "2 d 4 h")
        self.assertEqual(alerts.format_duration(-5), "0 min")


class LifecycleTests(unittest.TestCase):
    """plan()/advance()/record_sent()/close_unannounced() over several checks."""

    def test_alert_once_then_remind_then_recover(self):
        """A stale station alerts once, stays quiet, reminds after 12 h, then announces recovery and clears."""
        notes, state = run_check({}, envelope(40 * 60), NOW)
        self.assertEqual([(n["condition"], n["kind"]) for n in notes], [("stale", "alert")])
        self.assertEqual(notes[0]["title"], "Weather station not reporting")

        notes, state = run_check(state, envelope(41 * 60 + 60), NOW + 60)
        self.assertEqual(notes, [])

        later = NOW + 12 * 3600
        notes, state = run_check(state, envelope(12 * 3600 + 40 * 60, ), later)
        self.assertEqual([n["kind"] for n in notes], ["reminder"])
        self.assertTrue(notes[0]["message"].startswith("Still happening"))

        notes, state = run_check(state, {"timestamp_ms": int(later * 1000), "station_status": None}, later + 60)
        self.assertEqual([(n["condition"], n["kind"]) for n in notes], [("stale", "recovered")])
        self.assertEqual(notes[0]["tags"], "white_check_mark")
        self.assertEqual(state, {})

    def test_no_reminders_when_remind_hours_is_zero(self):
        """remind_hours = 0 means a single alert per incident."""
        cfg = dict(CFG, remind_hours=0)
        _, state = run_check({}, envelope(40 * 60), NOW, cfg)
        notes, _ = run_check(state, envelope(40 * 60), NOW + 48 * 3600, cfg)
        self.assertEqual(notes, [])

    def test_failed_alert_is_retried(self):
        """An alert that fails to send is planned again on the next check."""
        notes, state = run_check({}, envelope(40 * 60), NOW, deliver=False)
        self.assertEqual(len(notes), 1)
        notes, state = run_check(state, envelope(41 * 60), NOW + 60)
        self.assertEqual([n["kind"] for n in notes], ["alert"])
        self.assertIsNotNone(state["stale"]["last_notified"])

    def test_failed_recovery_is_retried(self):
        """A recovery notice that fails to send is planned again until it goes through."""
        _, state = run_check({}, envelope(40 * 60), NOW)
        notes, state = run_check(state, envelope(60), NOW + 60, deliver=False)
        self.assertEqual([n["kind"] for n in notes], ["recovered"])
        notes, state = run_check(state, envelope(60), NOW + 120)
        self.assertEqual([n["kind"] for n in notes], ["recovered"])
        self.assertEqual(state, {})

    def test_problem_that_clears_before_any_send_is_forgotten(self):
        """A condition that clears before its alert was ever delivered gets no recovery notice."""
        _, state = run_check({}, envelope(40 * 60), NOW, deliver=False)
        notes, state = run_check(state, envelope(60), NOW + 60)
        self.assertEqual(notes, [])
        self.assertEqual(state, {})

    def test_recovery_notices_off(self):
        """recovery = no: a cleared condition is dropped silently."""
        cfg = dict(CFG, recovery_notices=False)
        _, state = run_check({}, envelope(40 * 60), NOW, cfg)
        notes, state = run_check(state, envelope(60), NOW + 60, cfg)
        self.assertEqual(notes, [])
        self.assertEqual(state, {})

    def test_several_conditions_in_condition_order(self):
        """A stale, offline, low-battery reading alerts for all three, in CONDITIONS order."""
        notes, _ = run_check({}, envelope(40 * 60, online=False, battery_low=True), NOW)
        self.assertEqual([n["condition"] for n in notes], ["stale", "offline", "battery_low"])
        self.assertEqual(notes[2]["tags"], "battery")


if __name__ == "__main__":
    unittest.main()
