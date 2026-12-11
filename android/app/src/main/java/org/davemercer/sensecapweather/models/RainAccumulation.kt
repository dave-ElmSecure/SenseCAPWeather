package org.davemercer.sensecapweather.models

import java.time.Instant
import kotlin.math.max

/**
 * The rolling-rain maths — a port of ios/SenseCAP_Weather/Models/RainAccumulation.swift.
 * SenseCAP's Rain Accumulation ("4213") is a running total since the station was last reset, so
 * it is never shown raw: every surface shows rain summed from the non-negative steps between
 * consecutive readings, where a drop (a station reset) counts the whole new reading as new rain.
 */
object RainAccumulation {
    /** SenseCAP's Rain Accumulation measurement_id. */
    const val MEASUREMENT_ID = "4213"

    /** The window the tile and each chart point cover: 24 hours, in seconds. */
    const val TRAILING_WINDOW_SECONDS: Long = 24 * 3600

    /**
     * For each point at or after [displayStart], the rain that fell in the [window] seconds ending
     * at it — what the Rain chart plots. Earlier points are a lead-in used only as window history.
     * Each window baselines on the first reading inside it, so the newest point equals
     * [rollingTotal] over the same readings (i.e. the tile).
     * @param pointsAscending raw `4213` readings, oldest first.
     * @param window the window length in seconds (> 0).
     * @param displayStart the first time to return a point for.
     * @return one point per input point at or after [displayStart], each value ≥ 0.
     */
    fun trailingTotals(
        pointsAscending: List<HistoryPoint>,
        window: Long = TRAILING_WINDOW_SECONDS,
        displayStart: Instant,
    ): List<HistoryPoint> {
        val cumulative = DoubleArray(pointsAscending.size)
        var running = 0.0
        var previous: Double? = null
        pointsAscending.forEachIndexed { i, point ->
            previous?.let { prev -> running += max(0.0, if (point.value >= prev) point.value - prev else point.value) }
            cumulative[i] = running
            previous = point.value
        }
        val totals = ArrayList<HistoryPoint>()
        var windowIndex = 0
        pointsAscending.forEachIndexed { i, point ->
            val windowStart = point.date.minusSeconds(window)
            while (windowIndex < i && pointsAscending[windowIndex].date.isBefore(windowStart)) windowIndex++
            if (!point.date.isBefore(displayStart)) {
                totals.add(HistoryPoint(point.date, max(0.0, cumulative[i] - cumulative[windowIndex])))
            }
        }
        return totals
    }

    /**
     * The rain that fell across a window — the chart's "Total for period shown".
     * @param pointsAscending raw `4213` readings, oldest first.
     * @param from window start (inclusive).
     * @param to window end (inclusive).
     * @return [rollingTotal] of the readings inside the window, or null when none fall inside it.
     */
    fun total(pointsAscending: List<HistoryPoint>, from: Instant, to: Instant): Double? {
        val values = pointsAscending.filter { !it.date.isBefore(from) && !it.date.isAfter(to) }.map { it.value }
        return if (values.isEmpty()) null else rollingTotal(values)
    }

    /**
     * Sums the non-negative increases between consecutive readings; a drop counts the new value whole.
     * @param valuesAscending raw `4213` values, oldest first.
     * @return the rain total in mm (≥ 0; 0 for fewer than two values).
     */
    fun rollingTotal(valuesAscending: List<Double>): Double {
        var total = 0.0
        var previous: Double? = null
        for (value in valuesAscending) {
            previous?.let { prev -> total += max(0.0, if (value >= prev) value - prev else value) }
            previous = value
        }
        return max(0.0, total)
    }
}
