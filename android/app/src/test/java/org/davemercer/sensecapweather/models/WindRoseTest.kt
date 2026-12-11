package org.davemercer.sensecapweather.models

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

/** Port of ios/SenseCAP_WeatherTests/Models/WindRoseTests.swift. */
class WindRoseTest {
    private fun at(seconds: Long, value: Double) = HistoryPoint(Instant.ofEpochSecond(seconds), value)

    @Test fun pairing() {
        val rose = WindRose.from(listOf(at(0, 90.0), at(300, 180.0)), listOf(at(1, 3.0), at(299, 5.0), at(900, 2.0)))
        assertEquals(2, rose.total)
        assertEquals(listOf(0, 1, 0, 0, 0), rose.sectors[4])
        assertEquals(listOf(0, 0, 1, 0, 0), rose.sectors[8])
    }

    @Test fun binning() {
        val rose = WindRose.fromPairs(listOf(359.0 to 1.0, 11.0 to 3.0, 12.0 to 9.0, 180.0 to 0.2))
        assertEquals(listOf(1, 1, 0, 0, 0), rose.sectors[0])
        assertEquals(listOf(0, 0, 0, 0, 1), rose.sectors[1])
        assertEquals(1, rose.calm)
        assertEquals(4, rose.total)
        assertEquals(0, rose.prevailingSector)
        assertNull(WindRose.fromPairs(listOf(0.0 to 0.1)).prevailingSector)
    }

    @Test fun limitCoversTheRange() {
        assertEquals(HistoryRange.DAY.limit, WindRose.limit(HistoryRange.DAY))
        assertEquals(HistoryRange.WEEK.limit, WindRose.limit(HistoryRange.WEEK))
        assertTrue(WindRose.limit(HistoryRange.MONTH) >= 30 * 24 * 12)
    }
}
