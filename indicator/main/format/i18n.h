#pragma once

// Translations for the Indicator's on-screen text: French, German,
// Spanish, Italian, Dutch, and Brazilian and European Portuguese, with
// English as the source language and fallback.
//
// The Indicator has no system language of its own, so the language is the
// one the paired iPhone's SenseCAP Weather app runs in: the app sends it
// (as a tag such as "fr" or "pt-BR") alongside the SenseCAP credentials
// during BLE pairing (net/provisioning.c), and storage/language_store.c
// keeps it in NVS across reboots. A device set up by on-screen manual
// entry stays in English.
//
// Strings are looked up by their exact English text — `tr("Sunrise")` —
// so code reads naturally and a string missing from the table just shows
// in English. printf-style strings are keyed with their conversion
// specifiers (`tr("Feels like %s")`), and every translation keeps the same
// specifiers in the same order (C's printf can't reorder arguments). The
// table itself is generated into i18n_strings.c; see indicator/README.md's
// "Translations" for how to add a string.
//
// Pure C with no ESP-IDF dependency, so host_tests/ can exercise it.

#include <stdbool.h>
#include <stddef.h>

// The languages the UI can show. I18N_EN must stay 0 (the default), and
// the order of the rest must match each i18n_entry_t's `text` columns.
typedef enum {
    I18N_EN = 0,
    I18N_FR,
    I18N_DE,
    I18N_ES,
    I18N_IT,
    I18N_NL,
    I18N_PT_BR,
    I18N_PT_PT,
    I18N_LANG_COUNT, // number of languages, English included; not a language itself
} i18n_lang_t;

// One translated string: its English text and one translation per
// non-English language, in i18n_lang_t order (text[0] is French, text[6]
// European Portuguese). All strings are UTF-8.
typedef struct {
    const char *english;
    const char *text[I18N_LANG_COUNT - 1];
} i18n_entry_t;

// The generated table (i18n_strings.c), sorted by strcmp() on `english`
// so tr() can binary-search it, and its length.
extern const i18n_entry_t I18N_STRINGS[];
extern const size_t I18N_STRING_COUNT;

// Sets the language every later tr()/date call uses. Called once at boot
// from the stored setting, and again when pairing delivers a new one.
// lang: any i18n_lang_t below I18N_LANG_COUNT; anything else selects English.
void i18n_set_language(i18n_lang_t lang);

// Returns: the current language (I18N_EN until i18n_set_language() is called).
i18n_lang_t i18n_language(void);

// Maps a BCP 47 language tag to a supported language: the primary
// subtag decides ("fr-CA" is French), except Portuguese, where "pt-BR"
// (either case, "-" or "_") is Brazilian and any other "pt" tag European.
// tag: e.g. "de", "pt-BR", "pt_PT"; NULL or "" gives English.
// Returns: the matching i18n_lang_t, or I18N_EN for anything unsupported.
i18n_lang_t i18n_lang_from_tag(const char *tag);

// Returns: the canonical tag for `lang` ("en", "fr", …, "pt-BR", "pt-PT"),
// the form language_store.c saves; "en" for an out-of-range value.
const char *i18n_lang_tag(i18n_lang_t lang);

// Translates a string into the current language.
// english: the English text, exactly as keyed in the table (must not be NULL).
// Returns: the translation, or `english` itself (English UI, or a string
// with no translation). The result is a string literal or `english`; never
// free it.
const char *tr(const char *english);

// Writes a day and month, with the year when `year` isn't -1, in the
// current language's usual short form: "Oct 31" / "Oct 4, 2024" in
// English, "31 oct." in French, "31. Okt." in German, "31 de out." in
// Portuguese.
// month0: 0 (January) .. 11. day: 1..31. year: e.g. 2024, or -1 to omit it.
// out/out_size: destination buffer; always NUL-terminated when out_size > 0.
void i18n_format_month_day(int month0, int day, int year, char *out, size_t out_size);

// Returns: the strftime() pattern for a short numeric date in the current
// language — month first in English ("%m/%d/%y"), day first elsewhere
// ("%d/%m/%y", German "%d.%m.%y", Dutch "%d-%m-%y"); with_year false drops
// the year ("%m/%d", "%d/%m", "%d.%m.", "%d-%m").
const char *i18n_numeric_date_format(bool with_year);
