"""Translations for the human-readable pages (current_weather.py,
current_weather_txt.py, and the HTML fragments they load).

The visitor's language comes from the browser's own preference — the
`Accept-Language` request header, which Apache hands a CGI script as the
`HTTP_ACCEPT_LANGUAGE` environment variable — the web counterpart of the
native apps following the device language. Supported: French, German,
Spanish, Italian, Dutch, and Brazilian and European Portuguese; anything
else gets English.

Strings are looked up by their English text (with `{0}`, `{1}`
placeholders where a value goes in), so an untranslated string just shows
in English. The translations themselves live in `_translations.py`.

The JSON endpoints (view_latest_telemetry_data.py, list_telemetry_data.py)
stay byte-for-byte SenseCAP passthroughs and never call into this module.
Each CGI invocation is its own process, so the language is read once per
request and cached at module level.
"""

import os

from _translations import TRANSLATIONS

# Languages with a translation, as BCP 47 tags. "en" (the source text) is
# implicit and isn't listed.
SUPPORTED = ("fr", "de", "es", "it", "nl", "pt-BR", "pt-PT")

# The language picked for this request, cached by `language()`.
_language = None


def negotiate(accept_language):
    """Pick the best supported language for an Accept-Language header.

    Tags are tried in order of their q-value (highest first, header order
    breaking ties). A tag matches on its primary language: "fr-CA" gets
    French. Portuguese is split by region: "pt-BR" gets Brazilian
    Portuguese and any other "pt" tag European Portuguese. An English tag,
    or no match at all, gives English.

    Args:
        accept_language: the raw header value, e.g. "fr-CH, fr;q=0.9, en;q=0.8",
            or None/"" when the browser sent none.

    Returns:
        "en" or one of `SUPPORTED`.
    """
    if not accept_language:
        return "en"
    weighted = []
    for position, part in enumerate(accept_language.split(",")):
        fields = part.strip().split(";")
        tag = fields[0].strip().lower()
        if not tag:
            continue
        q = 1.0
        for field in fields[1:]:
            name, _, value = field.strip().partition("=")
            if name.strip() == "q":
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        if q > 0:
            weighted.append((-q, position, tag))
    for _, _, tag in sorted(weighted):
        primary, _, region = tag.partition("-")
        if primary == "en":
            return "en"
        if primary == "pt":
            return "pt-BR" if region == "br" else "pt-PT"
        if primary in SUPPORTED:
            return primary
    return "en"


def language():
    """The current request's language (see `negotiate`), read once from
    the CGI environment.

    Returns:
        "en" or one of `SUPPORTED`.
    """
    global _language
    if _language is None:
        _language = negotiate(os.environ.get("HTTP_ACCEPT_LANGUAGE"))
    return _language


def set_language(lang):
    """Override the request's language — for tests.

    Args:
        lang: "en", one of `SUPPORTED`, or None to re-read the environment
            on the next `language()` call.
    """
    global _language
    _language = lang


def t(english):
    """Translate a string into the request's language.

    Args:
        english: the English text, exactly as it's keyed in `_translations.py`.

    Returns:
        The translation, or `english` itself (English visitor, or no
        translation for this string).
    """
    lang = language()
    if lang == "en":
        return english
    return TRANSLATIONS.get(english, {}).get(lang, english)


def tf(english_format, *args):
    """Translate a format string, then fill in its `{0}`, `{1}`, … placeholders.

    Args:
        english_format: the English format string, e.g. "Could not reach the SenseCAP API: {0}".
        *args: the values for its placeholders (a translation may reorder them).

    Returns:
        The translated, filled-in text.
    """
    return t(english_format).format(*args)


# Abbreviated month names, January first, per language.
_MONTHS = {
    "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
    "fr": "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.".split(),
    "de": "Jan. Feb. März Apr. Mai Juni Juli Aug. Sept. Okt. Nov. Dez.".split(),
    "es": "ene feb mar abr may jun jul ago sept oct nov dic".split(),
    "it": "gen feb mar apr mag giu lug ago set ott nov dic".split(),
    "nl": "jan feb mrt apr mei jun jul aug sep okt nov dec".split(),
    "pt-BR": "jan. fev. mar. abr. mai. jun. jul. ago. set. out. nov. dez.".split(),
    "pt-PT": "jan. fev. mar. abr. mai. jun. jul. ago. set. out. nov. dez.".split(),
}

# Abbreviated weekday names, Monday first (datetime.weekday() order), per language.
_WEEKDAYS = {
    "en": "Mon Tue Wed Thu Fri Sat Sun".split(),
    "fr": "lun. mar. mer. jeu. ven. sam. dim.".split(),
    "de": "Mo. Di. Mi. Do. Fr. Sa. So.".split(),
    "es": "lun mar mié jue vie sáb dom".split(),
    "it": "lun mar mer gio ven sab dom".split(),
    "nl": "ma di wo do vr za zo".split(),
    "pt-BR": "seg. ter. qua. qui. sex. sáb. dom.".split(),
    "pt-PT": "seg. ter. qua. qui. sex. sáb. dom.".split(),
}


def weekday_abbr(d):
    """A date's abbreviated weekday name in the request's language.

    Args:
        d: a `datetime.date` or `datetime.datetime`.

    Returns:
        e.g. "Mon" in English, "lun." in French.
    """
    return _WEEKDAYS[language()][d.weekday()]


def month_day(d):
    """A short day-and-month in the request's language.

    Args:
        d: a `datetime.date` or `datetime.datetime`.

    Returns:
        e.g. "Dec 9" in English, "9 déc." in French, "9. Dez." in German.
    """
    lang = language()
    month = _MONTHS[lang][d.month - 1]
    if lang == "en":
        return f"{month} {d.day}"
    if lang == "de":
        return f"{d.day}. {month}"
    if lang.startswith("pt"):
        return f"{d.day} de {month}"
    return f"{d.day} {month}"


def full_date(d):
    """A short date with the year, in the request's language.

    Args:
        d: a `datetime.date` or `datetime.datetime`.

    Returns:
        e.g. "Dec 9, 2026" in English, "9 déc. 2026" in French,
        "9 de dez. de 2026" in Portuguese.
    """
    lang = language()
    if lang == "en":
        return f"{month_day(d)}, {d.year}"
    if lang.startswith("pt"):
        return f"{month_day(d)} de {d.year}"
    return f"{month_day(d)} {d.year}"


def html_lang():
    """The request's language as an HTML `lang` attribute value.

    Returns:
        e.g. "en", "fr", "pt-BR".
    """
    return language()

