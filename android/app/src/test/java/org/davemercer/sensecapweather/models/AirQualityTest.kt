package org.davemercer.sensecapweather.models

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneOffset

/** Port of ios/SenseCAP_WeatherTests/Models/AirQualityTests.swift. */
class AirQualityTest {
    @Test fun tiers() {
        assertEquals(AQIRisk.GOOD, AQIRisk.tier(0))
        assertEquals(AQIRisk.GOOD, AQIRisk.tier(50))
        assertEquals(AQIRisk.MODERATE, AQIRisk.tier(51))
        assertEquals(AQIRisk.MODERATE, AQIRisk.tier(100))
        assertEquals(AQIRisk.UNHEALTHY_SENSITIVE, AQIRisk.tier(101))
        assertEquals(AQIRisk.UNHEALTHY, AQIRisk.tier(151))
        assertEquals(AQIRisk.VERY_UNHEALTHY, AQIRisk.tier(201))
        assertEquals(AQIRisk.HAZARDOUS, AQIRisk.tier(301))
        assertEquals(AQIRisk.HAZARDOUS, AQIRisk.tier(500))
    }

    @Test fun severityMapping() {
        assertEquals(Severity.GOOD, AQIRisk.GOOD.severity)
        assertEquals(Severity.WARNING, AQIRisk.MODERATE.severity)
        assertEquals(Severity.SERIOUS, AQIRisk.UNHEALTHY_SENSITIVE.severity)
        assertEquals(Severity.CRITICAL, AQIRisk.UNHEALTHY.severity)
        assertEquals(Severity.CRITICAL, AQIRisk.VERY_UNHEALTHY.severity)
        assertEquals(Severity.CRITICAL, AQIRisk.HAZARDOUS.severity)
    }

    @Test fun nearestHourlyExactMatch() =
        assertEquals(5, AQIForecast(mapOf(1_000L to 5), emptyMap()).nearestHourlyAQI(Instant.ofEpochSecond(1)))

    @Test fun nearestHourlyWithinTolerance() =
        assertEquals(5, AQIForecast(mapOf(1_000L to 5, 10_000_000L to 9), emptyMap()).nearestHourlyAQI(Instant.ofEpochSecond(61), 30 * 60))

    @Test fun nearestHourlyOutsideToleranceReturnsNull() =
        assertNull(AQIForecast(mapOf(1_000L to 5), emptyMap()).nearestHourlyAQI(Instant.ofEpochSecond(3600), 0))

    @Test fun emptyForecastIsEmpty() {
        assertTrue(AQIForecast.EMPTY.hourly.isEmpty())
        assertTrue(AQIForecast.EMPTY.daily.isEmpty())
    }

    @Test fun dailyAQILookupAndKeyFormat() {
        val key = AQIForecast.dateKey(Instant.EPOCH, ZoneOffset.UTC)
        assertEquals("1970-01-01", key)
        assertEquals(42, AQIForecast(emptyMap(), mapOf(key to 42)).dailyAQI(Instant.EPOCH, ZoneOffset.UTC))
    }
}
