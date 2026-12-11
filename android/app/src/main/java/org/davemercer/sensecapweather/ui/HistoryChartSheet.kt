package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDownward
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material.icons.filled.WaterDrop
import androidx.compose.material.icons.filled.ZoomIn
import androidx.compose.material.icons.filled.ZoomOut
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.formatting.ReadingFormatter
import org.davemercer.sensecapweather.models.DevicePosition
import org.davemercer.sensecapweather.models.HistoryPoint
import org.davemercer.sensecapweather.models.HistoryRange
import org.davemercer.sensecapweather.models.MeasurementInfo
import org.davemercer.sensecapweather.models.RainAccumulation
import org.davemercer.sensecapweather.networking.AirQualityClient
import org.davemercer.sensecapweather.networking.SenseCAPClient
import java.time.Instant
import java.util.Locale
import kotlin.coroutines.cancellation.CancellationException

/** What a history chart plots. */
sealed class ChartSource {
    /** A SenseCAP measurement. */
    data class SenseCAP(val measurementID: String) : ChartSource()

    /** Open-Meteo US AQI at the station's position. */
    data class AirQuality(val position: DevicePosition) : ChartSource()
}

/** Measurements whose y axis gets 10% padding instead of fitting tightly (temperature, light). */
private val PADDED_Y_AXIS_IDS = setOf("4097", "4101")

/**
 * A tile's history in a bottom sheet (HistoryChartView.swift): 24 h / 1 week / 1 month, min/max
 * of what's visible, zoom controls, and for Rain Accumulation the trailing-24h series plus a
 * "Total for period shown" measured from the raw readings.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HistoryChartSheet(source: ChartSource, label: String, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    val units by app.settings.units.collectAsStateWithLifecycle()
    var range by remember { mutableStateOf(HistoryRange.DAY) }
    var points by remember { mutableStateOf<List<HistoryPoint>>(emptyList()) }
    var rawRain by remember { mutableStateOf<List<HistoryPoint>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var viewport by remember { mutableStateOf<ChartViewport?>(null) }
    var selected by remember { mutableStateOf<HistoryPoint?>(null) }
    val measurementID = (source as? ChartSource.SenseCAP)?.measurementID
    val isRain = measurementID == RainAccumulation.MEASUREMENT_ID

    LaunchedEffect(range) {
        loading = true
        try {
            when (source) {
                is ChartSource.SenseCAP -> {
                    val client = app.credentials.credentials.value?.let { SenseCAPClient(it) } ?: return@LaunchedEffect
                    if (isRain) {
                        val raw = client.fetchHistory(source.measurementID, range, RainAccumulation.TRAILING_WINDOW_SECONDS)
                        points = RainAccumulation.trailingTotals(raw, displayStart = Instant.now().minusSeconds(range.spanSeconds))
                        rawRain = raw
                    } else {
                        points = client.fetchHistory(source.measurementID, range)
                        rawRain = emptyList()
                    }
                }
                is ChartSource.AirQuality -> {
                    points = AirQualityClient().fetchHistory(source.position.latitude, source.position.longitude, range)
                    rawRain = emptyList()
                }
            }
            error = null
            selected = null
            viewport = points.firstOrNull()?.let { first ->
                val start = first.date.epochSecond.toDouble()
                ChartViewport(start, maxOf(points.last().date.epochSecond.toDouble(), start + 60))
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = errorMessage(context, e, Service.OPEN_METEO)
        } finally {
            loading = false
        }
    }

    val converted = if (measurementID == null) points else points.map {
        HistoryPoint(it.date, ReadingFormatter.chartValue(measurementID, it.value, "", units).first)
    }
    val unit = if (measurementID == null) stringResource(R.string.aqi_unit)
    else ReadingFormatter.chartValue(measurementID, 0.0, MeasurementInfo.info(measurementID).unit, units).second
    /**
     * The chart's one value format, used for Min/Max, the rain total and the selected point.
     * @param value a value already in the display unit.
     * @return it with one decimal for UV and rain (else ReadingFormatter.formatValue) and the unit.
     */
    fun format(value: Double): String {
        val number = if (measurementID == "4113" || isRain) String.format(Locale.ROOT, "%.1f", value) else ReadingFormatter.formatValue(value)
        return if (unit.isEmpty()) number else "$number $unit"
    }
    val vp = viewport
    val visible = vp?.visible?.let { (a, b) -> converted.filter { it.date.epochSecond.toDouble() in a..b } }.orEmpty()
    val yDomain: Pair<Double, Double>? = when {
        isRain -> 0.0 to (converted.maxOfOrNull { it.value }?.takeIf { it > 0 }?.times(1.1) ?: 1.0)
        measurementID in PADDED_Y_AXIS_IDS && converted.isNotEmpty() -> {
            var lo = converted.minOf { it.value }
            var hi = converted.maxOf { it.value }
            if (lo == hi) { lo -= 1; hi += 1 }
            val pad = (hi - lo) * 0.1
            (lo - pad) to (hi + pad)
        }
        else -> null
    }
    val span = vp?.zoomSpan ?: range.spanSeconds.toDouble()
    val xSkeleton = when {
        span <= 36 * 3600 -> "jm"
        span <= 10 * 86400 -> "EEEd"
        else -> "MMMd"
    }

    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(bottom = 24.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Text(label, style = MaterialTheme.typography.titleMedium, modifier = Modifier.align(Alignment.CenterHorizontally))
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                HistoryRange.entries.forEachIndexed { i, r ->
                    SegmentedButton(range == r, { range = r }, SegmentedButtonDefaults.itemShape(i, HistoryRange.entries.size)) {
                        Text(stringResource(r.labelRes))
                    }
                }
            }
            Box(Modifier.fillMaxWidth().height(340.dp), contentAlignment = Alignment.Center) {
                val err = error
                when {
                    loading && points.isEmpty() -> CircularProgressIndicator()
                    err != null -> Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Icon(Icons.Filled.Warning, null, tint = MaterialTheme.colorScheme.error)
                        Text(err, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                    }
                    points.isEmpty() || vp == null -> Caption(stringResource(R.string.no_data_for_range))
                    else -> Column(Modifier.alpha(if (loading) 0.4f else 1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Extreme(stringResource(R.string.min), visible.minOfOrNull { it.value }?.let(::format), Icons.Filled.ArrowDownward)
                            Row(Modifier.weight(1f), horizontalArrangement = Arrangement.Center) {
                                FilledTonalIconButton({ viewport = vp.zoomed(vp.visibleSpan / 2) }, enabled = vp.canZoomIn) {
                                    Icon(Icons.Filled.ZoomIn, stringResource(R.string.zoom_in))
                                }
                                FilledTonalIconButton({ viewport = vp.zoomed(vp.visibleSpan * 2) }, enabled = vp.isZoomed) {
                                    Icon(Icons.Filled.ZoomOut, stringResource(R.string.zoom_out))
                                }
                                FilledTonalIconButton({ viewport = vp.reset() }, enabled = vp.isZoomed) {
                                    Icon(Icons.Filled.Refresh, stringResource(R.string.reset_zoom))
                                }
                            }
                            Extreme(stringResource(R.string.max), visible.maxOfOrNull { it.value }?.let(::format), Icons.Filled.ArrowUpward)
                        }
                        if (isRain) {
                            val (a, b) = vp.visible
                            val total = RainAccumulation.total(rawRain, Instant.ofEpochSecond(a.toLong()), Instant.ofEpochSecond(b.toLong()))
                                ?.let { ReadingFormatter.chartValue(RainAccumulation.MEASUREMENT_ID, it, "", units).first }
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                SmallIconText(Icons.Filled.WaterDrop, stringResource(R.string.total_for_period_shown))
                                Text(total?.let(::format) ?: "—", style = MaterialTheme.typography.titleSmall)
                            }
                        }
                        selected?.let {
                            Caption("${Format.dateShortTime(it.date)} · ${format(it.value)}") // same formatting as Min/Max
                        }
                        LineChart(
                            converted, vp, yDomain,
                            xLabel = { Format.pattern(it, xSkeleton) },
                            onViewportChange = { viewport = it },
                            onSelect = { selected = it },
                            selected = selected?.let { s -> converted.firstOrNull { it.date == s.date } },
                            modifier = Modifier.fillMaxWidth().weight(1f),
                        )
                    }
                }
            }
        }
    }
}

/** "↓ Min / value" or "↑ Max / value". */
@Composable
private fun Extreme(title: String, value: String?, icon: androidx.compose.ui.graphics.vector.ImageVector) {
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        SmallIconText(icon, title)
        Text(value ?: "—", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold, maxLines = 1)
    }
}

