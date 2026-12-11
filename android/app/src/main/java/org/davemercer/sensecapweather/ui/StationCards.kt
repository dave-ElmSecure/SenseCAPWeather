package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.formatting.ReadingFormatter
import org.davemercer.sensecapweather.formatting.SpeedUnit
import org.davemercer.sensecapweather.formatting.TemperatureUnit
import org.davemercer.sensecapweather.formatting.roundHalfAwayFromZero
import org.davemercer.sensecapweather.models.Astronomy
import org.davemercer.sensecapweather.models.DerivedValues
import org.davemercer.sensecapweather.models.DevicePosition
import org.davemercer.sensecapweather.models.HistoryRange
import org.davemercer.sensecapweather.models.MeasurementInfo
import org.davemercer.sensecapweather.models.RecordEntry
import org.davemercer.sensecapweather.models.StationRecords
import org.davemercer.sensecapweather.models.ValueRange
import org.davemercer.sensecapweather.models.WindRose
import org.davemercer.sensecapweather.networking.SenseCAPClient
import java.time.Instant
import java.time.LocalDate
import java.util.Locale
import kotlin.coroutines.cancellation.CancellationException
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/** The em dash shown for a missing value. */
private const val DASH = "—"

/** One label/value row of a station card (CardRow). */
@Composable
fun CardRow(label: String, value: String, detail: String? = null) {
    Row(verticalAlignment = Alignment.Bottom) {
        Text(label, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
        Spacer(Modifier.weight(1f).widthIn(min = 8.dp))
        Text(value, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
        detail?.let { Caption(" $it") }
    }
}

/** Station-card value formatting (CardFormat). */
object CardFormat {
    /** °C → "71.2 °F" in [unit], to 0.1. */
    fun temperature(celsius: Double, unit: TemperatureUnit): String =
        "${ReadingFormatter.formatValue(roundHalfAwayFromZero(unit.convert(celsius) * 10) / 10)} ${unit.symbol}"

    /** "heating / cooling °F·d" (°C-days scaled by 1.8 for Fahrenheit). */
    fun degreeDays(heating: Double, cooling: Double, unit: TemperatureUnit): String {
        val fahrenheit = unit == TemperatureUnit.FAHRENHEIT
        val scale = if (fahrenheit) 1.8 else 1.0
        return String.format(Locale.ROOT, "%.1f / %.1f %s", heating * scale, cooling * scale, if (fahrenheit) "°F·d" else "°C·d")
    }

    /** m/s → "25.3 kn" in [unit], to 0.1. */
    fun speed(mps: Double, unit: SpeedUnit): String =
        "${ReadingFormatter.formatValue(roundHalfAwayFromZero(unit.convert(mps) * 10) / 10)} ${unit.symbol}"
}

/** The moon's lit part for a given elongation (MoonShape.swift), in a square of side [size]. */
private fun moonPath(elongation: Double, size: Float): Path {
    val r = size / 2
    val c = Offset(r, r)
    val rx = abs(cos(elongation * PI / 180)).toFloat() * r
    val waxing = elongation < 180
    val gibbous = elongation > 90 && elongation < 270
    val bulgeRight = waxing != gibbous
    return Path().apply {
        // Half-disc on the lit side: waxing lights the right.
        arcTo(Rect(c, r), -90f, if (waxing) 180f else -180f, true)
        for (i in 0..32) {
            val a = PI * i / 32 // 0 at bottom … π at top
            lineTo(c.x + (if (bulgeRight) 1 else -1) * rx * sin(a).toFloat(), c.y + r * cos(a).toFloat())
        }
        close()
    }
}

/** The Sun & Moon card: rise/set, day length, phase — recomputed every minute. */
@Composable
fun SunMoonCard(position: DevicePosition?) {
    val context = LocalContext.current
    StationCard(stringResource(R.string.sun_and_moon)) {
        if (position == null) {
            Caption(stringResource(R.string.station_position_unavailable))
            return@StationCard
        }
        val now by produceState(Instant.now()) { while (true) { delay(60_000); value = Instant.now() } }
        val s = remember(position, now.epochSecond / 60) { Astronomy.summary(position.latitude, position.longitude, now) }
        fun event(body: Astronomy.RiseSet, time: Instant?) = when {
            time != null -> Format.time(time)
            body.upAllDay -> context.getString(R.string.up_all_day)
            body.downAllDay -> context.getString(R.string.down_all_day)
            else -> context.getString(R.string.none_today)
        }
        CardRow(stringResource(R.string.sunrise), event(s.sun, s.sun.rise))
        CardRow(stringResource(R.string.sunset), event(s.sun, s.sun.set))
        CardRow(stringResource(R.string.day_length), s.dayLengthSeconds?.let {
            val minutes = roundHalfAwayFromZero(it / 60.0).toInt()
            stringResource(R.string.duration_hours_minutes, minutes / 60, String.format(Locale.ROOT, "%02d", minutes % 60))
        } ?: DASH)
        CardRow(stringResource(R.string.moonrise), event(s.moon, s.moon.rise))
        CardRow(stringResource(R.string.moonset), event(s.moon, s.moon.set))
        Row(Modifier.padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Canvas(Modifier.size(40.dp)) {
                drawCircle(Color.Gray.copy(alpha = 0.35f))
                drawPath(moonPath(s.phase.elongation, size.minDimension), Color(0xFFF2E6B8))
            }
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(stringResource(s.phase.nameRes), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                Caption(stringResource(R.string.moon_detail, roundHalfAwayFromZero(s.phase.illumination * 100).toInt(),
                    Format.pattern(s.nextFull, "MMMd"), Format.pattern(s.nextNew, "MMMd")))
            }
        }
    }
}

/** The Derived card: heat index, wind chill, degree days, ET₀. */
@Composable
fun DerivedCard(values: Map<String, Double>, temperatureRange: ValueRange?, latitude: Double?, records: StationRecords?) {
    val app = LocalContext.current.applicationContext as SenseCAPApplication
    val units by app.settings.units.collectAsStateWithLifecycle()
    val t = units.temperature
    StationCard(stringResource(R.string.derived)) {
        val heat = DerivedValues.heatIndexC(values["4097"], values["4098"])
        val chill = DerivedValues.windChillC(values["4097"], values["4105"])
        CardRow(stringResource(R.string.heat_index), heat?.let { CardFormat.temperature(it, t) } ?: DASH)
        CardRow(stringResource(R.string.wind_chill), chill?.let { CardFormat.temperature(it, t) } ?: DASH)
        temperatureRange?.let { range ->
            val (h, c) = DerivedValues.degreeDays(range.min, range.max)
            CardRow(stringResource(R.string.heat_cool_degree_days), CardFormat.degreeDays(h, c, t))
            latitude?.let {
                val et0 = DerivedValues.hargreavesET0(range.min, range.max, it, LocalDate.now().dayOfYear)
                CardRow(stringResource(R.string.et0_hargreaves), stringResource(R.string.mm_per_day, String.format(Locale.getDefault(), "%.1f", et0)))
            }
        }
        if (records != null && records.dayCount > 0) {
            CardRow(stringResource(R.string.degree_days_this_month), CardFormat.degreeDays(records.monthHeating, records.monthCooling, t))
        }
    }
}

/** The Records card: highest, lowest, top gust and wettest day on file. */
@Composable
fun RecordsCard(records: StationRecords?) {
    val app = LocalContext.current.applicationContext as SenseCAPApplication
    val units by app.settings.units.collectAsStateWithLifecycle()
    StationCard(stringResource(R.string.records)) {
        if (records == null || records.dayCount == 0) {
            Caption(stringResource(R.string.records_building))
            return@StationCard
        }
        @Composable
        fun row(label: String, entry: RecordEntry?, format: (Double) -> String) =
            if (entry == null) CardRow(label, DASH) else CardRow(label, format(entry.value), Format.recordDay(entry.day))
        row(stringResource(R.string.highest), records.high) { CardFormat.temperature(it, units.temperature) }
        row(stringResource(R.string.lowest), records.low) { CardFormat.temperature(it, units.temperature) }
        row(stringResource(R.string.top_gust), records.gust) { CardFormat.speed(it, units.speed) }
        row(stringResource(R.string.wettest_day), records.wettest) { String.format(Locale.getDefault(), "%.1f mm", it) }
        Caption(pluralStringResource(R.plurals.records_footer, records.dayCount, records.dayCount, Format.recordDay(records.since.orEmpty())))
    }
}

/** What the Wind Rose card shows (WindRoseCard.Display). */
enum class WindRoseDisplay {
    CHART, LOADING, FAILED, EMPTY;

    companion object {
        /**
         * @param shown the rose for the chosen range, or null until loaded.
         * @param failed the longer range's fetch failed; [dayFailed] the dashboard's daily summary did.
         */
        fun of(shown: WindRose?, range: HistoryRange, loading: Boolean, failed: Boolean, dayFailed: Boolean): WindRoseDisplay = when {
            shown != null && shown.total > 0 -> CHART
            loading -> LOADING
            range == HistoryRange.DAY && shown == null -> if (dayFailed) FAILED else LOADING
            failed -> FAILED
            else -> EMPTY
        }
    }
}

/** Speed band colours, light to dark blue. */
private val BAND_COLORS = listOf(Color(0xFFBAD4F5), Color(0xFF87B5ED), Color(0xFF4F94E0), Color(0xFF2970C2), Color(0xFF17478A))

/** Longer ranges are refetched after this long, ms. */
private const val WIND_ROSE_REFETCH_MS = 10 * 60 * 1000L

/**
 * The Wind Rose card: 16 sectors × 5 speed bands. The 24-hour rose comes from the dashboard's
 * daily summary; 7 and 30 days are fetched on demand and cached for 10 minutes.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun WindRoseCard(dayRose: WindRose?, dayFailed: Boolean, client: SenseCAPClient?) {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    val units by app.settings.units.collectAsStateWithLifecycle()
    val range by app.settings.windRoseRange.collectAsStateWithLifecycle()
    val fetched = remember { mutableStateMapOf<HistoryRange, Pair<WindRose, Long>>() }
    var loading by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    LaunchedEffect(range, client) {
        failed = false
        if (range == HistoryRange.DAY || client == null) return@LaunchedEffect
        fetched[range]?.let { if (System.currentTimeMillis() - it.second < WIND_ROSE_REFETCH_MS) return@LaunchedEffect }
        loading = true
        try {
            fetched[range] = client.fetchWindRose(range) to System.currentTimeMillis()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            if (fetched[range] == null) failed = true
        } finally {
            loading = false
        }
    }
    val shown = if (range == HistoryRange.DAY) dayRose else fetched[range]?.first
    val spanName = stringResource(
        when (range) {
            HistoryRange.DAY -> R.string.span_24_hours
            HistoryRange.WEEK -> R.string.span_7_days
            HistoryRange.MONTH -> R.string.span_30_days
        },
    )
    StationCard(stringResource(R.string.wind_rose)) {
        SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
            HistoryRange.entries.forEachIndexed { i, r ->
                SegmentedButton(range == r, { app.settings.setWindRoseRange(r) }, SegmentedButtonDefaults.itemShape(i, HistoryRange.entries.size)) {
                    Text(stringResource(r.labelRes))
                }
            }
        }
        when (WindRoseDisplay.of(shown, range, loading, failed, dayFailed)) {
            WindRoseDisplay.CHART -> {
                val rose = shown!!
                val description = stringResource(R.string.a11y_wind_rose, spanName)
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                    WindRoseChart(rose, Modifier.widthIn(max = 240.dp).fillMaxWidth().aspectRatio(1f).alpha(if (loading) 0.5f else 1f)
                        .semantics { contentDescription = description })
                }
                val edges = WindRose.SPEED_BANDS_MPS.map { units.speed.convert(it) }
                fun fmt(v: Double) = if (v >= 10 || v == roundHalfAwayFromZero(v)) String.format(Locale.getDefault(), "%.0f", v) else String.format(Locale.getDefault(), "%.1f", v)
                val labels = edges.zipWithNext { a, b -> "${fmt(a)}–${fmt(b)} ${units.speed.symbol}" } + "≥ ${fmt(edges.last())} ${units.speed.symbol}"
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    labels.forEachIndexed { i, label ->
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            Box(Modifier.size(10.dp).background(BAND_COLORS[i], RoundedCornerShape(2.dp)))
                            Caption(label)
                        }
                    }
                }
                val calm = roundHalfAwayFromZero(100.0 * rose.calm / rose.total).toInt()
                val prevailing = rose.prevailingSector?.let {
                    stringResource(R.string.mostly_from, Format.compassPoint(context, MeasurementInfo.compassPoints[it]))
                } ?: stringResource(R.string.calm)
                Caption(stringResource(R.string.wind_rose_footer, prevailing, calm))
            }
            WindRoseDisplay.LOADING -> Box(Modifier.fillMaxWidth().heightIn(min = 120.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
            WindRoseDisplay.FAILED -> Caption(stringResource(R.string.wind_rose_failed, spanName))
            WindRoseDisplay.EMPTY -> Caption(stringResource(R.string.wind_rose_empty, spanName))
        }
    }
}

/** The rose itself: rings, N/E/S/W, and stacked band wedges scaled to the busiest sector. */
@Composable
private fun WindRoseChart(rose: WindRose, modifier: Modifier) {
    val context = LocalContext.current
    val measurer = rememberTextMeasurer()
    val labelStyle = TextStyle(color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = MaterialTheme.typography.labelSmall.fontSize)
    val letters = listOf("N", "E", "S", "W").map { Format.compassPoint(context, it) }
    Canvas(modifier) {
        val c = center
        val outer = size.minDimension / 2 - 16.dp.toPx()
        val inner = 5.dp.toPx()
        listOf(0.25f, 0.5f, 0.75f, 1f).forEach { f ->
            drawCircle(Color.Gray.copy(alpha = 0.3f), inner + (outer - inner) * f, c, style = Stroke(1f))
        }
        letters.forEachIndexed { i, letter ->
            val a = i * PI / 2
            val text = measurer.measure(letter, labelStyle)
            val p = Offset(c.x + (outer + 9.dp.toPx()) * sin(a).toFloat(), c.y - (outer + 9.dp.toPx()) * cos(a).toFloat())
            drawText(text, topLeft = Offset(p.x - text.size.width / 2, p.y - text.size.height / 2))
        }
        val peak = max(rose.sectors.maxOfOrNull { it.sum() } ?: 1, 1).toFloat()
        val width = 360f / WindRose.SECTOR_COUNT
        rose.sectors.forEachIndexed { index, bands ->
            val a0 = index * width - width / 2 + 1.5f - 90f
            val sweep = width - 3f
            var r = inner
            bands.forEachIndexed { band, count ->
                if (count <= 0) return@forEachIndexed
                val next = r + (outer - inner) * count / peak
                val wedge = Path().apply {
                    arcTo(Rect(c, next), a0, sweep, true)
                    arcTo(Rect(c, r), a0 + sweep, -sweep, false)
                    close()
                }
                drawPath(wedge, BAND_COLORS[min(band, BAND_COLORS.size - 1)])
                r = next
            }
        }
    }
}
