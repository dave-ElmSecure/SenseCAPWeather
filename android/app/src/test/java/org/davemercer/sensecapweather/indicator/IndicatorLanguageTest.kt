package org.davemercer.sensecapweather.indicator

import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Locale

/** The language tag sent to the Indicator at pairing (iOS sends Bundle.preferredLocalizations.first). */
class IndicatorLanguageTest {
    @Test fun supportedLanguagesMapToTheirTags() {
        assertEquals("fr", IndicatorLanguage.tag(Locale.FRANCE))
        assertEquals("de", IndicatorLanguage.tag(Locale.forLanguageTag("de-AT")))
        assertEquals("es", IndicatorLanguage.tag(Locale.forLanguageTag("es-MX")))
        assertEquals("it", IndicatorLanguage.tag(Locale.ITALY))
        assertEquals("nl", IndicatorLanguage.tag(Locale.forLanguageTag("nl-BE")))
    }

    @Test fun portugueseIsBrazilianOnlyForBrazil() {
        assertEquals("pt-BR", IndicatorLanguage.tag(Locale.forLanguageTag("pt-BR")))
        assertEquals("pt-PT", IndicatorLanguage.tag(Locale.forLanguageTag("pt-PT")))
        assertEquals("pt-PT", IndicatorLanguage.tag(Locale.forLanguageTag("pt-AO")))
    }

    @Test fun everythingElseIsEnglish() {
        assertEquals("en", IndicatorLanguage.tag(Locale.JAPAN))
        assertEquals("en", IndicatorLanguage.tag(Locale.US))
    }
}
