package org.davemercer.sensecapweather.models

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.Instant

/** Port of ios/SenseCAP_WeatherTests/Models/NWSAlertTests.swift. */
class NWSAlertTest {
    private val now: Instant = Instant.parse("2026-12-08T20:00:00Z")

    /** One alert feature; a value of [JSONObject.NULL] removes that property. */
    private fun feature(overrides: Map<String, Any> = emptyMap()): JSONObject {
        val base = mutableMapOf<String, Any>(
            "id" to "urn:oid:1", "event" to "Wind Advisory", "headline" to "Wind Advisory issued December 8",
            "severity" to "Moderate", "messageType" to "Alert",
            "onset" to "2026-12-08T22:00:00+00:00", "ends" to "2026-12-09T06:00:00+00:00",
            "expires" to "2026-12-09T04:00:00+00:00", "senderName" to "NWS Seattle WA",
            "areaDesc" to "Western Whatcom County",
            "description" to "* WHAT...South winds 25 to\n35 mph.\n\n* WHERE...Lowlands.",
            "instruction" to "Use extra caution\nwhen driving.",
        )
        overrides.forEach { (k, v) -> if (v == JSONObject.NULL) base.remove(k) else base[k] = v }
        return JSONObject().put("properties", JSONObject(base as Map<*, *>))
    }

    private fun body(vararg features: Any) = JSONObject().put("features", JSONArray(features.toList())).toString()

    @Test fun reflowJoinsWrappedLinesAndKeepsParagraphs() {
        assertEquals("Line one continues here.\n\nSecond paragraph ends.", NWSAlert.reflow("Line one\r\ncontinues  here.\n\n\n\nSecond   paragraph\nends."))
        assertEquals("a\n\nb c", NWSAlert.reflow("a\n \nb\tc"))
        assertEquals("", NWSAlert.reflow(null))
        assertEquals("", NWSAlert.reflow("  \n "))
    }

    @Test fun normalizeMapsFields() {
        val alert = NWSAlert.normalize(body(feature()), now).single()
        assertEquals("Wind Advisory", alert.event)
        assertEquals(NWSAlertSeverity.MODERATE, alert.severity)
        assertEquals("NWS Seattle WA", alert.sender)
        assertEquals("Western Whatcom County", alert.area)
        assertEquals(Instant.parse("2026-12-08T22:00:00Z"), alert.starts)
        assertEquals(Instant.parse("2026-12-09T06:00:00Z"), alert.ends)
        assertEquals("* WHAT...South winds 25 to 35 mph.\n\n* WHERE...Lowlands.", alert.description)
        assertEquals("Use extra caution when driving.", alert.instruction)
    }

    @Test fun normalizeFallsBackToEffectiveAndExpires() {
        val alert = NWSAlert.normalize(body(feature(mapOf("onset" to JSONObject.NULL, "effective" to "2026-12-08T19:00:00+00:00", "ends" to JSONObject.NULL))), now).single()
        assertEquals(Instant.parse("2026-12-08T19:00:00Z"), alert.starts)
        assertEquals(Instant.parse("2026-12-09T04:00:00Z"), alert.ends)
    }

    @Test fun normalizeDropsCancelledEndedDuplicateAndMalformed() {
        val alerts = NWSAlert.normalize(
            body(
                feature(),
                feature(mapOf("id" to "urn:oid:2")),
                feature(mapOf("event" to "Flood Watch", "messageType" to "Cancel")),
                feature(mapOf("event" to "Frost Advisory", "ends" to "2026-12-08T19:59:00+00:00")),
                feature(mapOf("event" to "")),
                JSONObject.NULL, JSONObject(), JSONObject().put("properties", "nonsense"),
            ),
            now,
        )
        assertEquals(listOf("Wind Advisory"), alerts.map { it.event })
    }

    @Test fun normalizeSortsBySeverityThenStart() {
        val alerts = NWSAlert.normalize(
            body(
                feature(mapOf("event" to "B Minor", "headline" to "1", "severity" to "Minor")),
                feature(mapOf("event" to "Late Severe", "headline" to "2", "severity" to "Severe", "onset" to "2026-12-09T01:00:00+00:00")),
                feature(mapOf("event" to "Odd", "headline" to "3", "severity" to "Bogus")),
                feature(mapOf("event" to "Early Severe", "headline" to "4", "severity" to "Severe", "onset" to "2026-12-08T21:00:00+00:00")),
                feature(mapOf("event" to "Extreme", "headline" to "5", "severity" to "Extreme")),
            ),
            now,
        )
        assertEquals(listOf("Extreme", "Early Severe", "Late Severe", "B Minor", "Odd"), alerts.map { it.event })
        assertEquals(NWSAlertSeverity.UNKNOWN, alerts.last().severity)
    }

    @Test fun normalizeMalformedBodyYieldsNothing() {
        for (text in listOf("", "[]", "{}", "{\"features\": null}", "not json")) {
            assertEquals(text, emptyList<NWSAlert>(), NWSAlert.normalize(text, now))
        }
    }
}
