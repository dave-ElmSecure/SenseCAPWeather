"""Tests for apache/cgi-bin/_astronomy.py.

Checks sunrise/sunset against published almanac times, polar day/night,
moonrise/moonset and phase against known lunations, and the local-day bounds
across a DST change.
"""
import datetime
import unittest
from zoneinfo import ZoneInfo

import testutil  # noqa: F401

import _astronomy as astro

#: Seattle, for the mid-latitude checks.
SEATTLE = (47.6062, -122.3321, "America/Los_Angeles")


def local_noon(date_text, tz_name):
    """Unix seconds of local noon on a date."""
    return datetime.datetime.fromisoformat(date_text + "T12:00:00").replace(tzinfo=ZoneInfo(tz_name)).timestamp()


def clock(epoch_s, tz_name):
    """Local "HH:MM" of a moment."""
    return datetime.datetime.fromtimestamp(epoch_s, ZoneInfo(tz_name)).strftime("%H:%M")


def minutes(text):
    """Minutes past midnight of an "HH:MM" string."""
    h, m = text.split(":")
    return int(h) * 60 + int(m)


class SunTests(unittest.TestCase):
    """Sunrise/sunset."""

    def assertNear(self, epoch_s, expected, tz_name, tolerance=3):
        """A computed time is within `tolerance` minutes of an almanac "HH:MM"."""
        self.assertLessEqual(abs(minutes(clock(epoch_s, tz_name)) - minutes(expected)), tolerance)

    def test_seattle_solstices(self):
        """Matches USNO times for Seattle within 3 minutes."""
        lat, lon, tz = SEATTLE
        summer = astro.sun_moon_summary(lat, lon, tz, local_noon("2026-06-21", tz))
        self.assertNear(summer["sun"]["rise"], "05:11", tz)
        self.assertNear(summer["sun"]["set"], "21:11", tz)
        winter = astro.sun_moon_summary(lat, lon, tz, local_noon("2026-12-21", tz))
        self.assertNear(winter["sun"]["rise"], "07:55", tz)
        self.assertNear(winter["sun"]["set"], "16:20", tz)
        self.assertAlmostEqual(winter["day_length_s"] / 3600, 8.42, delta=0.1)

    def test_polar_day_and_night(self):
        """Svalbard has no sunrise or sunset at either solstice."""
        summer = astro.sun_moon_summary(78.2, 15.6, "UTC", local_noon("2026-06-21", "UTC"))
        self.assertTrue(summer["sun"]["up_all_day"])
        self.assertEqual(summer["day_length_s"], 86400)
        winter = astro.sun_moon_summary(78.2, 15.6, "UTC", local_noon("2026-12-21", "UTC"))
        self.assertTrue(winter["sun"]["down_all_day"])
        self.assertEqual(winter["day_length_s"], 0)


class MoonTests(unittest.TestCase):
    """Moon phase, rise and set."""

    def test_phase_at_known_full_and_new_moons(self):
        """2024-04-23 23:49 UTC was full; 2024-04-08 18:21 UTC was new (the eclipse)."""
        full = astro.moon_phase(datetime.datetime(2024, 4, 23, 23, 49, tzinfo=datetime.timezone.utc).timestamp())
        self.assertEqual(full["name"], "Full Moon")
        self.assertGreater(full["illumination"], 0.99)
        new = astro.moon_phase(datetime.datetime(2024, 4, 8, 18, 21, tzinfo=datetime.timezone.utc).timestamp())
        self.assertEqual(new["name"], "New Moon")
        self.assertLess(new["illumination"], 0.01)

    def test_next_full_moon(self):
        """From 2024-04-10, the next full moon is 2024-04-23 23:49 UTC, within an hour."""
        start = datetime.datetime(2024, 4, 10, tzinfo=datetime.timezone.utc).timestamp()
        expected = datetime.datetime(2024, 4, 23, 23, 49, tzinfo=datetime.timezone.utc).timestamp()
        self.assertLess(abs(astro.next_phase_time(start, 180) - expected), 3600)

    def test_moon_rises_and_sets_or_says_why(self):
        """Over a month in Seattle, every day has a moonrise or says there's none, and most have both."""
        lat, lon, tz = SEATTLE
        both = 0
        for day in range(1, 31):
            moon = astro.sun_moon_summary(lat, lon, tz, local_noon(f"2026-04-{day:02d}", tz))["moon"]
            self.assertTrue(moon["rise"] is not None or moon["set"] is not None or moon["up_all_day"]
                            or moon["down_all_day"])
            both += moon["rise"] is not None and moon["set"] is not None
        self.assertGreaterEqual(both, 26)

    def test_full_moon_rises_near_sunset(self):
        """On a full-moon day (2024-04-23), the Moon rises within an hour of sunset."""
        lat, lon, tz = SEATTLE
        day = astro.sun_moon_summary(lat, lon, tz, local_noon("2024-04-23", tz))
        self.assertLess(abs(day["moon"]["rise"] - day["sun"]["set"]), 3600)


class DayBoundsTests(unittest.TestCase):
    """local_day_bounds()."""

    def test_dst_day_is_23_hours(self):
        """The spring-forward day is 23 hours long."""
        start, end = astro.local_day_bounds(local_noon("2026-03-08", "America/Los_Angeles"), "America/Los_Angeles")
        self.assertEqual(end - start, 23 * 3600)

    def test_unknown_zone_falls_back_to_utc(self):
        """An unknown zone name is treated as UTC."""
        start, end = astro.local_day_bounds(86400 * 3 + 5, "Not/AZone")
        self.assertEqual((start, end), (86400 * 3, 86400 * 4))


if __name__ == "__main__":
    unittest.main()
