package org.davemercer.sensecapweather.models

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

/** Port of ios/SenseCAP_WeatherTests/Models/RainAccumulationTests.swift. */
class RainAccumulationTest {
    private val start: Instant = Instant.ofEpochSecond(0)
    private fun at(hours: Long): Instant = start.plusSeconds(hours * 3600)
    private fun series(values: List<Double>) = values.mapIndexed { i, v -> HistoryPoint(at(i.toLong()), v) }
    private fun exampleSeries() = series(listOf(1.0, 3.0, 3.0, 5.0, 10.0, 10.0, 10.0, 10.0, 11.0, 11.0))

    @Test fun sumsPositiveDeltas() = assertEquals(5.0, RainAccumulation.rollingTotal(listOf(100.0, 102.5, 105.0)), 0.0)
    @Test fun unchangedValuesAddNothing() = assertEquals(0.0, RainAccumulation.rollingTotal(listOf(50.0, 50.0)), 0.0)
    @Test fun dropIsTreatedAsStationResetNotNegativeDelta() = assertEquals(23.0, RainAccumulation.rollingTotal(listOf(100.0, 120.0, 3.0)), 0.0)

    @Test fun fewerThanTwoPointsReturnsZero() {
        assertEquals(0.0, RainAccumulation.rollingTotal(emptyList()), 0.0)
        assertEquals(0.0, RainAccumulation.rollingTotal(listOf(42.0)), 0.0)
    }

    @Test fun eachPointIsItsOwnTrailingWindowTotal() {
        val totals = RainAccumulation.trailingTotals(exampleSeries(), 3 * 3600, at(3))
        assertEquals(listOf(4.0, 7.0, 7.0, 5.0, 0.0, 1.0, 1.0), totals.map { it.value })
    }

    @Test fun leadInPointsAreUsedButNotReturned() {
        val totals = RainAccumulation.trailingTotals(exampleSeries(), 3 * 3600, at(8))
        assertEquals(listOf(at(8), at(9)), totals.map { it.date })
        assertEquals(listOf(1.0, 1.0), totals.map { it.value })
    }

    @Test fun trailingTotalsNewestEqualsRollingTotal() {
        val totals = RainAccumulation.trailingTotals(exampleSeries(), 3 * 3600, start)
        assertEquals(RainAccumulation.rollingTotal(listOf(10.0, 11.0, 11.0)), totals.last().value, 0.0)
    }

    @Test fun pointsWithoutAFullWindowUnderReportRatherThanCountingTheAccumulator() {
        val totals = RainAccumulation.trailingTotals(exampleSeries(), 3 * 3600, start)
        assertEquals(listOf(0.0, 2.0, 2.0, 4.0, 7.0, 7.0, 5.0, 0.0, 1.0, 1.0), totals.map { it.value })
    }

    @Test fun stationResetInsideAWindowNeverGoesNegative() {
        val totals = RainAccumulation.trailingTotals(series(listOf(100.0, 120.0, 5.0, 6.0)), 2 * 3600, start)
        assertEquals(listOf(0.0, 20.0, 25.0, 6.0), totals.map { it.value })
        assertTrue(totals.all { it.value >= 0 })
    }

    @Test fun emptySeriesReturnsNoPoints() = assertTrue(RainAccumulation.trailingTotals(emptyList(), displayStart = start).isEmpty())

    @Test fun totalCountsOnlyReadingsInsideTheWindow() =
        assertEquals(7.0, RainAccumulation.total(exampleSeries(), at(2), at(5))!!, 0.0)

    @Test fun totalOverTheWholeSeriesMatchesRollingTotal() {
        val s = exampleSeries()
        assertEquals(RainAccumulation.rollingTotal(s.map { it.value }), RainAccumulation.total(s, s.first().date, s.last().date)!!, 0.0)
    }

    @Test fun totalAcrossAStationResetNeverGoesNegative() =
        assertEquals(23.0, RainAccumulation.total(series(listOf(100.0, 120.0, 3.0)), start, at(2))!!, 0.0)

    @Test fun totalForAWindowWithOneOrNoReadings() {
        val s = exampleSeries()
        assertEquals(0.0, RainAccumulation.total(s, start, start.plusSeconds(60))!!, 0.0)
        assertNull(RainAccumulation.total(s, start.plusSeconds(60), start.plusSeconds(120)))
    }
}
