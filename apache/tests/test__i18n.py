"""Unit tests for cgi-bin/_i18n.py and its table, _translations.py."""

import datetime
import os
import re
import unittest
from unittest import mock

import testutil  # noqa: F401  (puts cgi-bin on sys.path)

import _common as common
import _i18n as i18n
import _station_status as ss
from _translations import TRANSLATIONS


class NegotiateTests(unittest.TestCase):
    """Unit tests for negotiate(): picking a language from Accept-Language."""

    def test_no_header_is_english(self):
        self.assertEqual(i18n.negotiate(None), "en")
        self.assertEqual(i18n.negotiate(""), "en")

    def test_primary_language_matches_any_region(self):
        self.assertEqual(i18n.negotiate("fr-CA"), "fr")
        self.assertEqual(i18n.negotiate("de-AT,de;q=0.9"), "de")
        self.assertEqual(i18n.negotiate("nl-BE"), "nl")

    def test_portuguese_is_split_by_region(self):
        self.assertEqual(i18n.negotiate("pt-BR"), "pt-BR")
        self.assertEqual(i18n.negotiate("pt-PT"), "pt-PT")
        # Any other Portuguese gets the European variant.
        self.assertEqual(i18n.negotiate("pt"), "pt-PT")
        self.assertEqual(i18n.negotiate("pt-AO"), "pt-PT")

    def test_highest_q_value_wins(self):
        self.assertEqual(i18n.negotiate("es;q=0.5, it;q=0.8"), "it")

    def test_header_order_breaks_ties(self):
        self.assertEqual(i18n.negotiate("it, es"), "it")

    def test_english_before_a_supported_language_stays_english(self):
        self.assertEqual(i18n.negotiate("en-US,en;q=0.9,fr;q=0.8"), "en")

    def test_unsupported_languages_are_skipped(self):
        self.assertEqual(i18n.negotiate("ja, es;q=0.7"), "es")
        self.assertEqual(i18n.negotiate("ja, zh"), "en")

    def test_zero_q_value_is_excluded(self):
        self.assertEqual(i18n.negotiate("fr;q=0, de;q=0.5"), "de")

    def test_language_reads_the_cgi_environment(self):
        i18n.set_language(None)
        try:
            with mock.patch.dict(os.environ, {"HTTP_ACCEPT_LANGUAGE": "nl-NL,nl;q=0.9"}):
                self.assertEqual(i18n.language(), "nl")
        finally:
            i18n.set_language(None)


class TranslateTests(unittest.TestCase):
    """Unit tests for t()/tf() and the date helpers."""

    def tearDown(self):
        i18n.set_language(None)

    def test_english_is_the_key_itself(self):
        i18n.set_language("en")
        self.assertEqual(i18n.t("Sunrise"), "Sunrise")
        self.assertEqual(i18n.tf("As of {0}", "noon"), "As of noon")

    def test_translates_and_fills_placeholders(self):
        i18n.set_language("fr")
        self.assertEqual(i18n.t("Sunrise"), "Lever du soleil")
        self.assertEqual(i18n.tf("Gusts {0}", "12 mph"), "Rafales 12 mph")

    def test_unknown_key_falls_back_to_english(self):
        i18n.set_language("de")
        self.assertEqual(i18n.t("Not a real string"), "Not a real string")

    def test_compass_points_follow_the_language(self):
        i18n.set_language("nl")
        self.assertEqual(i18n.t("SW"), "ZW")
        i18n.set_language("pt-BR")
        self.assertEqual(i18n.t("E"), "L")
        i18n.set_language("pt-PT")
        self.assertEqual(i18n.t("E"), "E")

    def test_dates_use_the_languages_own_names_and_order(self):
        d = datetime.date(2026, 12, 9)  # a Wednesday
        expected = {
            "en": ("Wed", "Dec 9, 2026"), "fr": ("mer.", "9 déc. 2026"), "de": ("Mi.", "9. Dez. 2026"),
            "es": ("mié", "9 dic 2026"), "it": ("mer", "9 dic 2026"), "nl": ("wo", "9 dec 2026"),
            "pt-BR": ("qua.", "9 de dez. de 2026"), "pt-PT": ("qua.", "9 de dez. de 2026"),
        }
        for lang, (weekday, full) in expected.items():
            with self.subTest(lang=lang):
                i18n.set_language(lang)
                self.assertEqual(i18n.weekday_abbr(d), weekday)
                self.assertEqual(i18n.full_date(d), full)

    def test_station_warning_is_translated(self):
        i18n.set_language("es")
        message = ss.warning_message({"kind": "battery_low", "percent": 12}, 0)
        self.assertEqual(message, "La batería de la estación está baja (12 %).")


class TranslationsTableTests(unittest.TestCase):
    """Consistency checks over every entry in _translations.py."""

    def test_every_key_has_every_language(self):
        for key, translations in TRANSLATIONS.items():
            with self.subTest(key=key):
                self.assertEqual(set(translations), set(i18n.SUPPORTED))
                self.assertTrue(all(translations.values()))

    def test_translations_keep_every_placeholder(self):
        for key, translations in TRANSLATIONS.items():
            placeholders = sorted(set(re.findall(r"\{\d\}", key)))
            for lang, text in translations.items():
                with self.subTest(key=key, lang=lang):
                    self.assertEqual(sorted(set(re.findall(r"\{\d\}", text))), placeholders)


class RespondHtmlTests(unittest.TestCase):
    """respond_html() labels the page's language for caches and browsers."""

    def tearDown(self):
        i18n.set_language(None)

    def test_sends_content_language_and_vary(self):
        i18n.set_language("it")
        raw = testutil.run_capturing_stdout(lambda: common.respond_html(200, "<p>ciao</p>"))
        header = raw.split(b"\r\n\r\n", 1)[0].decode()
        self.assertIn("Content-Language: it", header)
        self.assertIn("Vary: Accept-Language", header)


if __name__ == "__main__":
    unittest.main()
