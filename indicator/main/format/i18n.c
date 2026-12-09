#include "format/i18n.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// The language in use. Written by i18n_set_language() (at boot, and from
// the provisioning task when pairing delivers a language) and read by the
// UI task; a single aligned int, so a racing reader sees the old or the
// new value, never a torn one. Valid range: I18N_EN .. I18N_LANG_COUNT - 1.
static volatile int s_language = I18N_EN;

// Canonical tag per language, in i18n_lang_t order.
static const char *const LANG_TAGS[I18N_LANG_COUNT] = {"en", "fr", "de", "es", "it", "nl", "pt-BR", "pt-PT"};

// Abbreviated month names per language, January first. The Portuguese
// varieties share theirs.
static const char *const MONTHS[I18N_LANG_COUNT][12] = {
    {"Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"},
    {"janv.", "f\303\251vr.", "mars", "avr.", "mai", "juin", "juil.", "ao\303\273t", "sept.", "oct.", "nov.",
     "d\303\251c."},
    {"Jan.", "Feb.", "M\303\244rz", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sept.", "Okt.", "Nov.", "Dez."},
    {"ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"},
    {"gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"},
    {"jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"},
    {"jan.", "fev.", "mar.", "abr.", "mai.", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez."},
    {"jan.", "fev.", "mar.", "abr.", "mai.", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez."},
};

// See i18n.h.
void i18n_set_language(i18n_lang_t lang)
{
    s_language = ((int)lang >= 0 && lang < I18N_LANG_COUNT) ? (int)lang : I18N_EN;
}

// See i18n.h.
i18n_lang_t i18n_language(void)
{
    return (i18n_lang_t)s_language;
}

// See i18n.h.
i18n_lang_t i18n_lang_from_tag(const char *tag)
{
    if (tag == NULL || strlen(tag) < 2) {
        return I18N_EN;
    }
    char primary[3] = {(char)(tag[0] | 0x20), (char)(tag[1] | 0x20), '\0'}; // ASCII lower-case
    if (tag[2] != '\0' && tag[2] != '-' && tag[2] != '_') {
        return I18N_EN; // a three-letter or malformed primary subtag
    }
    if (strcmp(primary, "pt") == 0) {
        // "pt-BR"/"pt_br": the region subtag is exactly "br", any case.
        bool brazil = tag[2] != '\0' && (tag[3] | 0x20) == 'b' && (tag[4] | 0x20) == 'r' &&
                      (tag[5] == '\0' || tag[5] == '-' || tag[5] == '_');
        return brazil ? I18N_PT_BR : I18N_PT_PT;
    }
    for (int lang = I18N_FR; lang < I18N_PT_BR; lang++) {
        if (strcmp(primary, LANG_TAGS[lang]) == 0) {
            return (i18n_lang_t)lang;
        }
    }
    return I18N_EN;
}

// See i18n.h.
const char *i18n_lang_tag(i18n_lang_t lang)
{
    return ((int)lang >= 0 && lang < I18N_LANG_COUNT) ? LANG_TAGS[lang] : LANG_TAGS[I18N_EN];
}

// bsearch() comparator: `key` is the English string, `element` an entry.
// Returns: <0, 0 or >0 as strcmp() orders the two English strings.
static int compare_entry(const void *key, const void *element)
{
    return strcmp((const char *)key, ((const i18n_entry_t *)element)->english);
}

// See i18n.h.
const char *tr(const char *english)
{
    int lang = s_language;
    if (lang == I18N_EN) {
        return english;
    }
    const i18n_entry_t *entry =
        bsearch(english, I18N_STRINGS, I18N_STRING_COUNT, sizeof(I18N_STRINGS[0]), compare_entry);
    return entry != NULL ? entry->text[lang - 1] : english;
}

// See i18n.h.
void i18n_format_month_day(int month0, int day, int year, char *out, size_t out_size)
{
    if (out_size == 0) {
        return;
    }
    int lang = s_language;
    const char *month = MONTHS[lang][(month0 % 12 + 12) % 12];
    switch (lang) {
    case I18N_EN:
        if (year >= 0) snprintf(out, out_size, "%s %d, %d", month, day, year);
        else snprintf(out, out_size, "%s %d", month, day);
        break;
    case I18N_DE:
        if (year >= 0) snprintf(out, out_size, "%d. %s %d", day, month, year);
        else snprintf(out, out_size, "%d. %s", day, month);
        break;
    case I18N_PT_BR:
    case I18N_PT_PT:
        if (year >= 0) snprintf(out, out_size, "%d de %s de %d", day, month, year);
        else snprintf(out, out_size, "%d de %s", day, month);
        break;
    default: // French, Spanish, Italian, Dutch: "31 oct. 2024"
        if (year >= 0) snprintf(out, out_size, "%d %s %d", day, month, year);
        else snprintf(out, out_size, "%d %s", day, month);
        break;
    }
}

// See i18n.h.
const char *i18n_numeric_date_format(bool with_year)
{
    switch (s_language) {
    case I18N_EN: return with_year ? "%m/%d/%y" : "%m/%d";
    case I18N_DE: return with_year ? "%d.%m.%y" : "%d.%m.";
    case I18N_NL: return with_year ? "%d-%m-%y" : "%d-%m";
    default: return with_year ? "%d/%m/%y" : "%d/%m";
    }
}
