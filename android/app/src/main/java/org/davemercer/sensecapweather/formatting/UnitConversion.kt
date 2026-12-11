package org.davemercer.sensecapweather.formatting

import java.math.BigDecimal
import java.math.MathContext
import java.math.RoundingMode
import java.util.Locale
import kotlin.math.abs
import kotlin.math.floor

/**
 * Human-facing unit conversions — a port of ios/SenseCAP_Weather/Formatting/UnitConversion.swift,
 * which mirrors apache/cgi-bin/_weather_readings.py exactly (same constants), so a reading looks
 * identical on the web dashboard, the Apple apps and here. Each measurement's *selection* between
 * these lives in UnitPreferences.kt; this object is just the raw math.
 */
object UnitConversion {
    /** Pa → inHg factor. */
    private const val IN_HG_PER_PASCAL = 0.0002953

    /** Pa per mmHg. */
    private const val PASCALS_PER_MM_HG = 133.322

    /** m/s → knots factor. */
    private const val KNOTS_PER_MPS = 1.943844

    /** m/s → mph factor (and its inverse, for forecast wind normalisation). */
    private const val MPH_PER_MPS = 2.236936

    /** m/s → km/h factor. */
    private const val KPH_PER_MPS = 3.6

    /** One smoot, in meters — Oliver R. Smoot's height (https://en.wikipedia.org/wiki/Smoot). */
    private const val SMOOT_METERS = 1.7018

    /** One fortnight, in seconds (14 days). */
    private const val FORTNIGHT_SECONDS = 14.0 * 24 * 3600

    /**
     * Converts Celsius to Fahrenheit, rounded to 1 decimal place.
     * @param celsius temperature in °C (any finite value).
     * @return the °F value.
     */
    fun celsiusToFahrenheit(celsius: Double): Double = round10(celsius * 9 / 5 + 32)

    /**
     * Converts Fahrenheit to Celsius, rounded to 1 decimal place — used to normalise NWS/Open-Meteo
     * forecast temperatures (always °F) into the canonical Celsius before display conversion.
     * @param fahrenheit temperature in °F.
     * @return the °C value.
     */
    fun fahrenheitToCelsius(fahrenheit: Double): Double = round10((fahrenheit - 32) * 5 / 9)

    /**
     * Converts pascals to inches of mercury, rounded to 2 decimal places.
     * @param pascals pressure in Pa (≥ 0 in practice).
     * @return the inHg value.
     */
    fun pascalsToInHg(pascals: Double): Double = round100(pascals * IN_HG_PER_PASCAL)

    /**
     * Converts pascals to millimeters of mercury, rounded to 1 decimal place.
     * @param pascals pressure in Pa.
     * @return the mmHg value.
     */
    fun pascalsToMmHg(pascals: Double): Double = round10(pascals / PASCALS_PER_MM_HG)

    /**
     * Converts pascals to hectopascals, rounded to 1 decimal place.
     * @param pascals pressure in Pa.
     * @return the hPa value.
     */
    fun pascalsToHPa(pascals: Double): Double = round10(pascals / 100)

    /**
     * Converts m/s to knots, rounded to 1 decimal place.
     * @param metersPerSecond speed in m/s.
     * @return the knots value.
     */
    fun mpsToKnots(metersPerSecond: Double): Double = round10(metersPerSecond * KNOTS_PER_MPS)

    /**
     * Converts m/s to miles/hour, rounded to 1 decimal place.
     * @param metersPerSecond speed in m/s.
     * @return the mph value.
     */
    fun mpsToMph(metersPerSecond: Double): Double = round10(metersPerSecond * MPH_PER_MPS)

    /**
     * Converts m/s to km/h, rounded to 1 decimal place.
     * @param metersPerSecond speed in m/s.
     * @return the km/h value.
     */
    fun mpsToKph(metersPerSecond: Double): Double = round10(metersPerSecond * KPH_PER_MPS)

    /**
     * Converts m/s to smoots/fortnight, rounded to a whole number (a light breeze is already in the
     * millions, so fractions carry no meaning).
     * @param metersPerSecond speed in m/s.
     * @return the smoots/fortnight value.
     */
    fun mpsToSmootsPerFortnight(metersPerSecond: Double): Double =
        roundHalfAwayFromZero(metersPerSecond * FORTNIGHT_SECONDS / SMOOT_METERS)

    /**
     * Converts mph to m/s, unrounded (an intermediate step for forecast wind text).
     * @param milesPerHour speed in mph.
     * @return the m/s value.
     */
    fun mphToMps(milesPerHour: Double): Double = milesPerHour / MPH_PER_MPS

    /**
     * Rounds to 1 decimal place, half away from zero (Swift's `.rounded()` rule).
     * @param value any finite value.
     * @return `value` to the nearest tenth.
     */
    private fun round10(value: Double): Double = roundHalfAwayFromZero(value * 10) / 10

    /**
     * Rounds to 2 decimal places, half away from zero.
     * @param value any finite value.
     * @return `value` to the nearest hundredth.
     */
    private fun round100(value: Double): Double = roundHalfAwayFromZero(value * 100) / 100
}

/**
 * Rounds to the nearest whole number with ties going away from zero — Swift's default
 * `.rounded()` and C's `round()`, which every other platform here uses. Kotlin's own `round()`
 * rounds ties to even, which would disagree with them on values like 0.25 → 0.3.
 * @param value any finite value.
 * @return the nearest whole number, as a Double.
 */
fun roundHalfAwayFromZero(value: Double): Double =
    if (value < 0) -floor(-value + 0.5) else floor(value + 0.5)

/**
 * Per-measurement display strings for tiles and chart values — a port of the Swift
 * `ReadingFormatter`, parameterised by the user's [UnitPreferences].
 */
object ReadingFormatter {
    /**
     * Builds the display string for one reading's tile.
     * @param measurementID SenseCAP measurement_id ("4097" etc.); picks the conversion, if any.
     * @param value the raw value, in SenseCAP's own unit.
     * @param unit SenseCAP's own unit string, used for measurements with no conversion ("" for none).
     * @param preferences the user's display units.
     * @return e.g. "69.8 °F", "29.92 inHg", "5.2 kn", "3.0 mm", or "<value> <unit>".
     */
    fun displayString(measurementID: String, value: Double, unit: String, preferences: UnitPreferences): String {
        val suffix = if (unit.isEmpty()) "" else " $unit"
        return when (measurementID) {
            "4097" -> "${formatValue(preferences.temperature.convert(value))} ${preferences.temperature.symbol}"
            "4101" -> "${formatValue(preferences.pressure.convert(value))} ${preferences.pressure.symbol}"
            "4105", "4191" -> "${formatValue(preferences.speed.convert(value))} ${preferences.speed.symbol}"
            // Rain is a sum of 0.254 mm tipping-bucket steps: always exactly one decimal place.
            "4113", "4213" -> String.format(Locale.ROOT, "%.1f", value) + suffix
            else -> formatValue(value) + suffix
        }
    }

    /**
     * A single converted value plus its unit, for the history chart.
     * @param measurementID SenseCAP measurement_id.
     * @param rawValue the raw value in SenseCAP's unit.
     * @param fallbackUnit unit reported when the measurement has no conversion.
     * @param preferences the user's display units.
     * @return (converted value, display unit), or (rawValue, fallbackUnit) when unconverted.
     */
    fun chartValue(measurementID: String, rawValue: Double, fallbackUnit: String, preferences: UnitPreferences): Pair<Double, String> =
        when (measurementID) {
            "4097" -> preferences.temperature.convert(rawValue) to preferences.temperature.symbol
            "4101" -> preferences.pressure.convert(rawValue) to preferences.pressure.symbol
            "4105", "4191" -> preferences.speed.convert(rawValue) to preferences.speed.symbol
            else -> rawValue to fallbackUnit
        }

    /** Significant digits C's `%g` (and Python's `:g`) uses by default. */
    private const val G_PRECISION = 6

    /**
     * Formats like C's `%g` / Python's `f"{value:g}"`: 6 significant digits, trailing zeros removed,
     * exponential notation when the exponent is < -4 or ≥ 6. Java's own `%g` keeps trailing zeros and
     * uses different thresholds, so this is done by hand.
     * @param value any finite value.
     * @return e.g. "1.5", "12345.7", "1e+06", "1e-05", "-5", "0".
     */
    fun formatValue(value: Double): String {
        if (value == 0.0) return if (1.0 / value < 0) "-0" else "0"
        if (value.isNaN()) return "nan"
        if (value.isInfinite()) return if (value > 0) "inf" else "-inf"
        val rounded = BigDecimal(value).round(MathContext(G_PRECISION, RoundingMode.HALF_EVEN))
        val exponent = rounded.precision() - rounded.scale() - 1
        return if (exponent < -4 || exponent >= G_PRECISION) {
            val mantissa = rounded.movePointLeft(exponent).stripTrailingZeros().toPlainString()
            val sign = if (exponent < 0) "-" else "+"
            val digits = abs(exponent).toString().padStart(2, '0')
            "${mantissa}e$sign$digits"
        } else {
            rounded.stripTrailingZeros().toPlainString()
        }
    }
}
