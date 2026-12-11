package org.davemercer.sensecapweather.models

import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotSame
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.time.Instant
import java.time.ZoneOffset

/** Port of ios/SenseCAP_WeatherTests/Models/RecordsStoreTests.swift, plus backfill/persistence. */
class RecordsStoreTest {
    @get:Rule val folder = TemporaryFolder()
    private val day: Instant = Instant.ofEpochSecond(1704067200) // 2024-01-01T00:00Z
    private fun at(seconds: Long, value: Double) = HistoryPoint(day.plusSeconds(seconds), value)

    @Test fun daySummary() {
        val series = mapOf(
            "4097" to listOf(at(1, 3.0), at(2, -1.5), at(-1, -20.0)),
            "4191" to listOf(at(1, 9.0), at(3, 12.5)),
            "4213" to listOf(10.0, 11.0, 0.0, 0.5).mapIndexed { i, v -> at(i + 1L, v) },
        )
        assertEquals(DayRecord(tmax = 3.0, tmin = -1.5, gust = 12.5, rain = 1.5), DayRecord.from(series, day, day.plusSeconds(86400)))
    }

    @Test fun records() {
        val records = StationRecords.from(
            mapOf(
                "2023-12-31" to DayRecord(30.0, 20.0, 20.0, 9.0),
                "2024-01-01" to DayRecord(10.0, -5.0, 5.0, 0.0),
                "2024-01-02" to DayRecord(),
            ),
            today = "2024-01-02",
        )
        assertEquals(RecordEntry(30.0, "2023-12-31"), records.high)
        assertEquals(RecordEntry(-5.0, "2024-01-01"), records.low)
        assertEquals(RecordEntry(9.0, "2023-12-31"), records.wettest)
        assertEquals("2023-12-31", records.since)
        assertEquals(2, records.dayCount)
        assertEquals(18.333 - 2.5, records.monthHeating, 0.01)
    }

    @Test fun storeMissingDaysAndToday() = runTest {
        val store = RecordsStore("A1", folder.root, ZoneOffset.UTC)
        val now = day.plusSeconds(12 * 3600)
        val missing = store.missingDays(now)
        assertEquals(RecordsStore.HISTORY_DAYS, missing.size)
        assertEquals("2023-12-31", store.dayKey(missing[0]))
        val records = store.records(mapOf("4097" to listOf(at(60, 41.0))), now)
        assertEquals(RecordEntry(41.0, "2024-01-01"), records.high)
    }

    @Test fun refreshBackfillsThreeDaysNewestFirstAndPersists() = runTest {
        val asked = mutableListOf<Instant>()
        val source = SeriesSource { start, _ ->
            asked.add(start)
            mapOf("4097" to listOf(HistoryPoint(start.plusSeconds(60), 5.0)))
        }
        val now = day.plusSeconds(12 * 3600)
        RecordsStore("A1", folder.root, ZoneOffset.UTC).refresh(source, emptyMap(), now)
        assertEquals(listOf(day.minusSeconds(86400), day.minusSeconds(2 * 86400), day.minusSeconds(3 * 86400)), asked)
        val reopened = RecordsStore("A1", folder.root, ZoneOffset.UTC)
        assertEquals(RecordsStore.HISTORY_DAYS - 3, reopened.missingDays(now).size)
        assertTrue(folder.root.resolve("records-A1.json").exists())
    }

    @Test fun refreshStopsAtTheFirstFailedDay() = runTest {
        var calls = 0
        val source = SeriesSource { _, _ ->
            calls++
            throw java.io.IOException("offline")
        }
        RecordsStore("A1", folder.root, ZoneOffset.UTC).refresh(source, emptyMap(), day.plusSeconds(3600))
        assertEquals(1, calls)
    }

    /** One store (one mutex, one in-memory copy) per station, so overlapping refreshes can't clobber the file. */
    @Test fun forDeviceSharesOneStorePerStation() {
        val dir = folder.newFolder()
        assertSame(RecordsStore.forDevice("2CF7F1C0AAAA0001", dir), RecordsStore.forDevice("2CF7F1C0AAAA0001", dir))
        assertNotSame(RecordsStore.forDevice("2CF7F1C0AAAA0001", dir), RecordsStore.forDevice("2CF7F1C0AAAA0002", dir))
    }
}
