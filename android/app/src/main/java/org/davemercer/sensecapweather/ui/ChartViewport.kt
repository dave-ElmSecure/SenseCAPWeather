package org.davemercer.sensecapweather.ui

import kotlin.math.max
import kotlin.math.min

/**
 * The history chart's visible window, in Unix seconds — the zoom/scroll maths of
 * HistoryChartView.swift (setZoom, clampedStart, resetZoom), kept pure so it's unit-tested.
 * @property fullStart/fullEnd the data's own span (fullEnd ≥ fullStart + 60).
 * @property zoomSpan the visible span when zoomed in, or null for the whole range.
 * @property start the visible window's start when zoomed.
 */
data class ChartViewport(val fullStart: Double, val fullEnd: Double, val zoomSpan: Double? = null, val start: Double = fullStart) {
    /** The whole data span, seconds. */
    val fullSpan: Double get() = fullEnd - fullStart

    /** The visible span, seconds. */
    val visibleSpan: Double get() = zoomSpan ?: fullSpan

    /** Whether the chart is zoomed in (and so scrollable). */
    val isZoomed: Boolean get() = zoomSpan != null

    /** The visible window, (start, end). */
    val visible: Pair<Double, Double>
        get() = zoomSpan?.let { span -> clamp(start, span).let { it to it + span } } ?: (fullStart to fullEnd)

    /** Whether zooming in further is possible. */
    val canZoomIn: Boolean get() = visibleSpan > min(MINIMUM_ZOOM_SPAN, fullSpan)

    /** Keeps a window of [span] inside the data. */
    private fun clamp(start: Double, span: Double) = min(max(start, fullStart), max(fullEnd - span, fullStart))

    /**
     * @param requested the wanted span, seconds; clamped to 30 minutes … the full span.
     * @return the viewport zoomed around the current centre; reaching the full span un-zooms.
     */
    fun zoomed(requested: Double): ChartViewport {
        val span = min(max(requested, min(MINIMUM_ZOOM_SPAN, fullSpan)), fullSpan)
        if (span >= fullSpan) return reset()
        val (a, b) = visible
        val centre = (a + b) / 2
        return copy(zoomSpan = span, start = clamp(centre - span / 2, span))
    }

    /** @return the viewport scrolled by [seconds] (positive = later), clamped to the data. */
    fun scrolledBy(seconds: Double): ChartViewport =
        zoomSpan?.let { copy(start = clamp(visible.first + seconds, it)) } ?: this

    /** @return the un-zoomed viewport. */
    fun reset(): ChartViewport = copy(zoomSpan = null, start = fullStart)

    companion object {
        /** The narrowest zoom, seconds (30 minutes). */
        const val MINIMUM_ZOOM_SPAN = 30 * 60.0
    }
}
