"""Tests for apache/cgi-bin/_dashboard_cards.py: each card's content and its fallbacks."""
import datetime
import unittest

import testutil  # noqa: F401

import _dashboard_cards as cards
import _wind_rose

UNITS_F = {"temperature": "fahrenheit", "pressure": "inHg", "speed": "knots"}
UNITS_C = {"temperature": "celsius", "pressure": "hPa", "speed": "metersPerSecond"}

#: 2026-06-21 12:00 in Seattle.
NOW_S = datetime.datetime(2026, 6, 21, 19, tzinfo=datetime.timezone.utc).timestamp()


class CardTests(unittest.TestCase):
    """The card renderers."""

    def test_sun_moon(self):
        """Shows sun and moon times and a phase; without a position, a note."""
        card = cards.render_sun_moon_card(47.6, -122.3, "America/Los_Angeles", NOW_S)
        for text in ("Sunrise", "5:1", "Sunset", "9:1", "Moonrise", "Moonset", "moon-icon", "% lit"):
            self.assertIn(text, card)
        self.assertIn("position unavailable", cards.render_sun_moon_card(None, None, "UTC"))

    def test_derived(self):
        """Heat index appears in the chosen unit; wind chill is a dash when undefined; ET₀ needs a latitude."""
        card = cards.render_derived_card({"4097": 32.2, "4098": 70, "4105": 2}, {"4097": [20, 33]}, 47.6, UNITS_F,
                                         now_s=NOW_S)
        self.assertIn("105.8 °F", card)
        self.assertIn("Wind chill</span><span>—", card)
        self.assertIn("mm/day", card)
        self.assertIn("°F·d", card)
        card = cards.render_derived_card({"4097": 5}, {"4097": [0, 10]}, None, UNITS_C, now_s=NOW_S)
        self.assertNotIn("mm/day", card)
        self.assertIn("°C·d", card)

    def test_records(self):
        """Values and dates when there's history, a placeholder before."""
        records = {"high": (30.0, "2026-06-01"), "low": (-2.0, "2026-01-02"), "gust": (15.0, "2026-03-03"),
                   "wettest": None, "since": "2026-01-01", "day_count": 120}
        card = cards.render_records_card(records, UNITS_C)
        self.assertIn("30 °C", card)
        self.assertIn("Jun 1, 2026", card)
        self.assertIn("Wettest day</span><span>—", card)
        self.assertIn("120 days", card)
        self.assertIn("Building history", cards.render_records_card(None, UNITS_C))

    def test_wind_rose(self):
        """Labels follow the speed unit; no readings gives a note."""
        self.assertEqual(cards.speed_band_labels(UNITS_C)[0], "0.5–2 m/s")
        self.assertTrue(cards.speed_band_labels(UNITS_F)[-1].startswith("≥ 16"))
        card = cards.render_wind_rose_card(_wind_rose.bin_pairs([(90, 3.0)]), UNITS_C)
        self.assertIn("Mostly from E", card)
        self.assertIn("No wind readings", cards.render_wind_rose_card(None, UNITS_C))
        # The range picker, with 24h selected, pointing the script at the station.
        picker = cards.render_wind_rose_card(None, UNITS_C, "2CF7")
        self.assertIn('data-rose-range="7d"', picker)
        self.assertIn('data-rose-range="30d"', picker)
        self.assertIn('class="range-btn active" data-rose-range="24h"', picker)
        self.assertIn('"deviceEui": "2CF7"', picker)
        self.assertIn("in the last 30 days", cards.render_wind_rose_body(None, UNITS_C, "30d"))

    def test_radar(self):
        """The radar card embeds the position and RainViewer; nothing without a position."""
        section = cards.render_radar_section(47.6, -122.3)
        self.assertIn('"lat": 47.6', section)
        self.assertIn("rainviewer", section.lower())
        self.assertIn("leaflet@1.9.4", section)
        self.assertEqual(cards.render_radar_section(None, 1), "")

    def test_moon_drawing_phases(self):
        """Full and new moons draw a full-width and zero-width lit region."""
        self.assertIn("A21.0,21.0 0 0 0 22.0,1.0", cards.moon_svg(180))
        self.assertIn("A0.0,21.0", cards.moon_svg(90))


if __name__ == "__main__":
    unittest.main()
