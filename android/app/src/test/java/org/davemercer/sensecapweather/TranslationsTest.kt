package org.davemercer.sensecapweather

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Every user-visible string is translated into all seven languages the other platforms ship
 * (CLAUDE.md "Requirements"), with the same format placeholders as the English, so a missing
 * key or a dropped/mistyped `%1$s` fails here rather than at run time.
 */
class TranslationsTest {
    /** The resource folders for fr, de, es, it, nl, pt-BR and pt-PT. */
    private val locales = listOf("fr", "de", "es", "it", "nl", "pt-rBR", "pt-rPT")

    /** Unit tests run with the app module as the working directory. */
    private val res = File("src/main/res")

    /** Matches a positional format placeholder such as `%1$s` or `%2$d`. */
    private val placeholder = Regex("""%(\d+)\$[sd]""")

    /**
     * @param folder e.g. "values-fr".
     * @return name → text for every translatable `<string>`, plus "name#quantity" for plural items.
     */
    private fun strings(folder: String): Map<String, String> {
        val doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(File(res, "$folder/strings.xml"))
        val out = mutableMapOf<String, String>()
        val strings = doc.getElementsByTagName("string")
        for (i in 0 until strings.length) {
            val e = strings.item(i) as Element
            if (e.getAttribute("translatable") != "false") out[e.getAttribute("name")] = e.textContent
        }
        val plurals = doc.getElementsByTagName("plurals")
        for (i in 0 until plurals.length) {
            val p = plurals.item(i) as Element
            val items = p.getElementsByTagName("item")
            for (j in 0 until items.length) {
                val item = items.item(j) as Element
                out["${p.getAttribute("name")}#${item.getAttribute("quantity")}"] = item.textContent
            }
        }
        return out
    }

    /** The sorted placeholders in [text], e.g. ["%1$s", "%2$d"]. */
    private fun placeholders(text: String) = placeholder.findAll(text).map { it.value }.toSortedSet()

    @Test
    fun everyLocaleHasEveryEnglishStringAndPlural() {
        val english = strings("values")
        for (locale in locales) {
            val translated = strings("values-$locale")
            val missing = english.keys - translated.keys
            assertTrue("values-$locale is missing $missing", missing.isEmpty())
        }
    }

    @Test
    fun everyTranslationKeepsTheEnglishPlaceholders() {
        val english = strings("values")
        for (locale in locales) {
            for ((name, text) in strings("values-$locale")) {
                val source = english[name] ?: continue
                assertEquals("values-$locale/$name", placeholders(source), placeholders(text))
            }
        }
    }

    /**
     * Plural quantities legitimately differ by language (French has CLDR "many", English doesn't),
     * so this compares string and plural names, not each plural's quantities.
     */
    @Test
    fun noLocaleHasKeysEnglishLacks() {
        val english = strings("values").keys.map { it.substringBefore('#') }.toSet()
        for (locale in locales) {
            val extra = strings("values-$locale").keys.map { it.substringBefore('#') }.toSet() - english
            assertTrue("values-$locale has stale keys $extra", extra.isEmpty())
        }
    }
}
