package org.davemercer.sensecapweather.models

import org.davemercer.sensecapweather.formatting.ReadingFormatter
import org.davemercer.sensecapweather.formatting.UnitPreferences
import java.util.Locale
import kotlin.math.abs

/**
 * A change between two raw readings.
 * @property from the reading closest to 3 hours before [to]'s, raw unit.
 * @property to the newest reading, raw unit.
 */
data class ValueTrend(val from: Double, val to: Double)

/** Which way a trend points; the UI draws ↗, ↘ or →. */
enum class TrendDirection { RISING, FALLING, STEADY }

/**
 * 3-hour trends for the Temperature and Pressure tiles — a port of
 * ios/SenseCAP_Weather/Models/Trend.swift.
 */
object Trend {
    /** The trend window: 3 hours (the WMO pressure-tendency window), in seconds. */
    const val WINDOW_SECONDS: Long = 3 * 3600

    /** How far from the 3-hour mark the older reading may be: 45 minutes, in seconds. */
    const val TOLERANCE_SECONDS: Long = 45 * 60

    /** Changes smaller than these (raw units: 0.5 °C, 70 Pa) count as steady; only these IDs get trends. */
    val steadyThresholds: Map<String, Double> = mapOf("4097" to 0.5, "4101" to 70.0)

    /**
     * Compares the newest reading with the one closest to 3 hours before it.
     * @param pointsAscending readings oldest first.
     * @return the trend, or null when no reading lies within 45 minutes of the 3-hour mark.
     */
    fun trend(pointsAscending: List<HistoryPoint>): ValueTrend? {
        val newest = pointsAscending.lastOrNull() ?: return null
        val target = newest.date.epochSecond - WINDOW_SECONDS
        var best: HistoryPoint? = null
        for (point in pointsAscending.dropLast(1)) {
            val distance = abs(point.date.epochSecond - target)
            if (distance <= TOLERANCE_SECONDS && (best == null || distance < abs(best.date.epochSecond - target))) best = point
        }
        return best?.let { ValueTrend(it.value, newest.value) }
    }

    /**
     * @param trend the change.
     * @param measurementID which measurement, for its steady threshold.
     * @return STEADY for a change under the threshold (or zero), else RISING/FALLING.
     */
    fun direction(trend: ValueTrend, measurementID: String): TrendDirection {
        val change = trend.to - trend.from
        val threshold = steadyThresholds[measurementID] ?: 0.0
        if (abs(change) < threshold || change == 0.0) return TrendDirection.STEADY
        return if (change > 0) TrendDirection.RISING else TrendDirection.FALLING
    }

    /**
     * The signed change in the user's units, e.g. "+1.2 hPa" or "−3.6 °F" (typographic minus; no sign
     * when it rounds to zero). inHg gets two decimals, everything else one. Both ends are converted
     * before subtracting, so a temperature change carries no +32 offset. The UI wraps this in the
     * translated "%1$s in 3h".
     * @param trend the raw change.
     * @param measurementID which measurement.
     * @param unit SenseCAP's unit, used when the measurement has no conversion.
     * @param preferences the user's units.
     * @return the formatted change and unit.
     */
    fun changeString(trend: ValueTrend, measurementID: String, unit: String, preferences: UnitPreferences): String {
        val (fromValue, _) = ReadingFormatter.chartValue(measurementID, trend.from, unit, preferences)
        val (toValue, toUnit) = ReadingFormatter.chartValue(measurementID, trend.to, unit, preferences)
        val decimals = if (toUnit == "inHg") 2 else 1
        var number = String.format(Locale.ROOT, "%+.${decimals}f", toValue - fromValue)
        if (number.toDouble() == 0.0) number = String.format(Locale.ROOT, "%.${decimals}f", 0.0)
        number = number.replace("-", "−")
        return if (toUnit.isEmpty()) number else "$number $toUnit"
    }
}

/**
 * The all-measurements 24-hour history behind the tiles' low/high and trend lines.
 * @property extremes each measurement's 24h low/high (Wind Direction excluded; rain as trailing-24h totals).
 * @property trends 3-hour trends for Temperature and Pressure.
 * @property series every measurement's raw 24h readings, oldest first (feeds Records and the wind rose).
 */
data class DailySummary(
    val extremes: Map<String, ValueRange>,
    val trends: Map<String, ValueTrend>,
    val series: Map<String, List<HistoryPoint>> = emptyMap(),
)
