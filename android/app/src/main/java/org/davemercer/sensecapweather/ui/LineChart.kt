package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroidSize
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import org.davemercer.sensecapweather.formatting.ReadingFormatter
import org.davemercer.sensecapweather.models.HistoryPoint
import java.time.Instant
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.pow

/** Width reserved for the y-axis labels, dp. */
private const val Y_AXIS_DP = 44

/** Height reserved for the x-axis labels, dp. */
private const val X_AXIS_DP = 20

/** About this many gridlines/labels per axis. */
private const val TICK_COUNT = 5

/**
 * "Nice" axis ticks (1, 2, 5 × 10ⁿ steps) covering [low, high].
 * @return ascending tick values.
 */
fun niceTicks(low: Double, high: Double, count: Int = TICK_COUNT): List<Double> {
    if (high <= low) return listOf(low)
    val raw = (high - low) / count
    val magnitude = 10.0.pow(floor(log10(raw)))
    val step = listOf(1.0, 2.0, 5.0, 10.0).map { it * magnitude }.first { it >= raw }
    val first = ceil(low / step) * step
    return generateSequence(first) { it + step }.takeWhile { it <= high + step * 1e-9 }.toList()
}

/**
 * The history chart: a Catmull-Rom line over a light area fill, with y gridlines and x time labels,
 * pinch-to-zoom and drag-to-scroll ([viewport]), and tap-to-inspect ([onSelect]).
 * @param points converted values, ascending by time.
 * @param viewport the visible window.
 * @param yDomain a fixed y range, or null to fit the visible points.
 * @param xLabel formats a time for the x axis.
 * @param onViewportChange called with the zoomed/scrolled viewport.
 * @param onSelect called with the point nearest a tap.
 */
@Composable
fun LineChart(
    points: List<HistoryPoint>,
    viewport: ChartViewport,
    yDomain: Pair<Double, Double>?,
    xLabel: (Instant) -> String,
    onViewportChange: (ChartViewport) -> Unit,
    onSelect: (HistoryPoint?) -> Unit,
    selected: HistoryPoint?,
    modifier: Modifier = Modifier,
) {
    val measurer = rememberTextMeasurer()
    val lineColor = MaterialTheme.colorScheme.primary
    val gridColor = MaterialTheme.colorScheme.outlineVariant
    val labelStyle = TextStyle(color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = MaterialTheme.typography.labelSmall.fontSize)
    val (x0, x1) = viewport.visible
    val visible = points.filter { it.date.epochSecond.toDouble() in x0..x1 }
    val (yLow, yHigh) = yDomain ?: run {
        val values = visible.map { it.value }
        val lo = values.minOrNull() ?: 0.0
        val hi = values.maxOrNull() ?: 1.0
        if (lo == hi) (lo - 1) to (hi + 1) else lo to hi
    }
    val ticks = niceTicks(yLow, yHigh)
    // The gesture handler below lives across recompositions, so it reads the viewport through
    // this state: a zoom-button press or Reset between gestures is seen by the next pinch/drag.
    val latestViewport by rememberUpdatedState(viewport)
    val latestOnViewportChange by rememberUpdatedState(onViewportChange)

    Canvas(
        modifier
            .pointerInput(viewport.fullStart, viewport.fullEnd) {
                // Within one gesture, events arrive faster than recomposition, so chain from the
                // last value this gesture produced; between gestures, re-seed from latestViewport.
                var pending: ChartViewport? = null
                awaitEachGesture {
                    pending = null
                    // Like detectTransformGestures: ignore movement until it passes touch slop,
                    // so a slightly shaky tap selects a point instead of panning.
                    var pastSlop = false
                    var zoomSoFar = 1f
                    var panSoFar = Offset.Zero
                    awaitFirstDown(requireUnconsumed = false)
                    do {
                        val event = awaitPointerEvent()
                        val zoom = event.calculateZoom()
                        val pan = event.calculatePan()
                        if (!pastSlop) {
                            zoomSoFar *= zoom
                            panSoFar += pan
                            val zoomMotion = abs(1 - zoomSoFar) * event.calculateCentroidSize(useCurrent = false)
                            pastSlop = zoomMotion > viewConfiguration.touchSlop || panSoFar.getDistance() > viewConfiguration.touchSlop
                            if (!pastSlop) continue
                        }
                        var v = pending ?: latestViewport
                        if (zoom != 1f) v = v.zoomed(v.visibleSpan / zoom)
                        val plotWidth = size.width - Y_AXIS_DP.dp.toPx()
                        if (pan.x != 0f && plotWidth > 0) v = v.scrolledBy(-pan.x / plotWidth * v.visibleSpan)
                        if (v != (pending ?: latestViewport)) {
                            pending = v
                            latestOnViewportChange(v)
                            event.changes.forEach { if (it.positionChanged()) it.consume() }
                        }
                    } while (event.changes.any { it.pressed })
                }
            }
            .pointerInput(points, viewport) {
                detectTapGestures { offset ->
                    val left = Y_AXIS_DP.dp.toPx()
                    val plotWidth = size.width - left
                    if (plotWidth <= 0 || visible.isEmpty()) return@detectTapGestures onSelect(null)
                    val t = x0 + (offset.x - left) / plotWidth * (x1 - x0)
                    onSelect(visible.minByOrNull { abs(it.date.epochSecond - t) })
                }
            },
    ) {
        val plot = Rect(Y_AXIS_DP.dp.toPx(), 8.dp.toPx(), size.width, size.height - X_AXIS_DP.dp.toPx())
        if (plot.width <= 0 || plot.height <= 0) return@Canvas
        fun px(p: HistoryPoint) = Offset(
            (plot.left + (p.date.epochSecond - x0) / (x1 - x0) * plot.width).toFloat(),
            (plot.bottom - (p.value - yLow) / (yHigh - yLow) * plot.height).toFloat(),
        )
        // Y gridlines and labels.
        ticks.forEach { tick ->
            val y = (plot.bottom - (tick - yLow) / (yHigh - yLow) * plot.height).toFloat()
            if (y < plot.top - 1 || y > plot.bottom + 1) return@forEach
            drawLine(gridColor, Offset(plot.left, y), Offset(plot.right, y), 1f)
            val text = measurer.measure(ReadingFormatter.formatValue(tick), labelStyle)
            drawText(text, topLeft = Offset(plot.left - text.size.width - 4.dp.toPx(), y - text.size.height / 2))
        }
        // X gridlines and labels.
        repeat(TICK_COUNT) { i ->
            val t = x0 + (x1 - x0) * (i + 0.5) / TICK_COUNT
            val x = (plot.left + (t - x0) / (x1 - x0) * plot.width).toFloat()
            drawLine(gridColor, Offset(x, plot.top), Offset(x, plot.bottom), 1f)
            val text = measurer.measure(xLabel(Instant.ofEpochSecond(t.toLong())), labelStyle)
            drawText(text, topLeft = Offset(x - text.size.width / 2, plot.bottom + 2.dp.toPx()))
        }
        // Points just outside the window too, so the line reaches the edges.
        val first = points.indexOfFirst { it.date.epochSecond >= x0 }.let { if (it <= 0) 0 else it - 1 }
        val last = points.indexOfLast { it.date.epochSecond <= x1 }.let { if (it < 0) -1 else minOf(it + 1, points.size - 1) }
        if (last < first) return@Canvas
        val offsets = points.subList(first, last + 1).map(::px)
        val line = Path().apply {
            moveTo(offsets[0].x, offsets[0].y)
            for (i in 0 until offsets.size - 1) {
                val p0 = offsets[max(i - 1, 0)]
                val p1 = offsets[i]
                val p2 = offsets[i + 1]
                val p3 = offsets[minOf(i + 2, offsets.size - 1)]
                cubicTo(
                    p1.x + (p2.x - p0.x) / 6, p1.y + (p2.y - p0.y) / 6,
                    p2.x - (p3.x - p1.x) / 6, p2.y - (p3.y - p1.y) / 6,
                    p2.x, p2.y,
                )
            }
        }
        val area = Path().apply {
            addPath(line)
            lineTo(offsets.last().x, plot.bottom)
            lineTo(offsets.first().x, plot.bottom)
            close()
        }
        clipRect(plot.left, plot.top - 4.dp.toPx(), plot.right, plot.bottom) {
            drawPath(area, lineColor.copy(alpha = 0.12f))
            drawPath(line, lineColor, style = Stroke(2.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
            selected?.let {
                val p = px(it)
                drawLine(gridColor, Offset(p.x, plot.top), Offset(p.x, plot.bottom), 2f)
                drawCircle(lineColor, 4.dp.toPx(), p)
            }
        }
    }
}
