package org.davemercer.sensecapweather.ui

import org.davemercer.sensecapweather.models.HistoryRange
import org.davemercer.sensecapweather.models.WindRose
import org.junit.Assert.assertEquals
import org.junit.Test

/** Port of ios/SenseCAP_WeatherTests/Views/WindRoseCardDisplayTests.swift. */
class WindRoseDisplayTest {
    private val emptyRose = WindRose.from(emptyList(), emptyList())
    private val oneSampleRose = WindRose.fromPairs(listOf(90.0 to 3.0))
    private fun display(shown: WindRose?, range: HistoryRange = HistoryRange.DAY, loading: Boolean = false, failed: Boolean = false, dayFailed: Boolean = false) =
        WindRoseDisplay.of(shown, range, loading, failed, dayFailed)

    @Test fun emptyDayShowsNoReadings() = assertEquals(WindRoseDisplay.EMPTY, display(emptyRose))
    @Test fun dayNotYetLoadedSpins() = assertEquals(WindRoseDisplay.LOADING, display(null))
    @Test fun dayFailedShowsFailure() = assertEquals(WindRoseDisplay.FAILED, display(null, dayFailed = true))
    @Test fun roseWithSamplesShowsChart() {
        assertEquals(WindRoseDisplay.CHART, display(oneSampleRose))
        assertEquals(WindRoseDisplay.CHART, display(oneSampleRose, HistoryRange.WEEK, loading = true))
    }
    @Test fun longerRanges() {
        assertEquals(WindRoseDisplay.LOADING, display(null, HistoryRange.WEEK, loading = true))
        assertEquals(WindRoseDisplay.FAILED, display(null, HistoryRange.MONTH, failed = true))
        assertEquals(WindRoseDisplay.EMPTY, display(emptyRose, HistoryRange.WEEK))
    }
    @Test fun dayFailedIgnoredForLongerRanges() = assertEquals(WindRoseDisplay.EMPTY, display(emptyRose, HistoryRange.WEEK, dayFailed = true))
}
