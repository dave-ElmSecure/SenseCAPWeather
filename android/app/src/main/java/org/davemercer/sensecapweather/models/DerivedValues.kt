package org.davemercer.sensecapweather.models

import org.davemercer.sensecapweather.formatting.roundHalfAwayFromZero
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.math.tan

/** The Derived card's maths — a port of ios/SenseCAP_Weather/Models/DerivedValues.swift. */
object DerivedValues {
    /** Heat index is defined at or above this, °F. */
    private const val HEAT_INDEX_MIN_F = 80.0

    /** Wind chill is defined at or below this, °F. */
    private const val WIND_CHILL_MAX_F = 50.0

    /** …and with at least this much wind, mph. */
    private const val WIND_CHILL_MIN_MPH = 3.0

    /** Degree-day base: 65 °F in °C (18.3). */
    const val DEGREE_DAY_BASE_C = (65.0 - 32.0) * 5.0 / 9.0

    /** Solar constant, MJ m⁻² min⁻¹ (FAO-56). */
    private const val SOLAR_CONSTANT = 0.0820

    /** MJ m⁻² day⁻¹ → mm/day of evaporation equivalent. */
    private const val MJ_TO_MM = 0.408

    /**
     * NWS heat index.
     * @param airC air temperature °C, or null.
     * @param humidity relative humidity 0…100, or null.
     * @return °C to 0.1, or null when either input is missing or it's below 80 °F.
     */
    fun heatIndexC(airC: Double?, humidity: Double?): Double? {
        if (airC == null || humidity == null) return null
        val t = airC * 9 / 5 + 32
        if (t < HEAT_INDEX_MIN_F) return null
        val rh = humidity
        val simple = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094)
        var hi = simple
        if ((simple + t) / 2 >= 80) {
            hi = -42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh -
                0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh +
                0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh
            if (rh < 13 && t <= 112) hi -= ((13 - rh) / 4) * sqrt((17 - abs(t - 95)) / 17)
            else if (rh > 85 && t <= 87) hi += ((rh - 85) / 10) * ((87 - t) / 5)
        }
        return roundHalfAwayFromZero(((hi - 32) * 5 / 9) * 10) / 10
    }

    /**
     * NWS wind chill.
     * @return °C to 0.1, or null when missing input, above 50 °F, or under 3 mph.
     */
    fun windChillC(airC: Double?, windMetersPerSecond: Double?): Double? {
        if (airC == null || windMetersPerSecond == null) return null
        val t = airC * 9 / 5 + 32
        val mph = windMetersPerSecond * 2.236936
        if (t > WIND_CHILL_MAX_F || mph < WIND_CHILL_MIN_MPH) return null
        val v = mph.pow(0.16)
        val f = 35.74 + 0.6215 * t - 35.75 * v + 0.4275 * t * v
        return roundHalfAwayFromZero(((f - 32) * 5 / 9) * 10) / 10
    }

    /**
     * Heating and cooling degree days from a day's low and high, 65 °F base.
     * @return (heating, cooling), each ≥ 0, in °C-days.
     */
    fun degreeDays(minC: Double, maxC: Double): Pair<Double, Double> {
        val mean = (minC + maxC) / 2
        return max(0.0, DEGREE_DAY_BASE_C - mean) to max(0.0, mean - DEGREE_DAY_BASE_C)
    }

    /**
     * FAO-56 extraterrestrial radiation Ra.
     * @param latitude degrees.
     * @param dayOfYear 1…366.
     * @return MJ m⁻² day⁻¹, ≥ 0.
     */
    fun extraterrestrialRadiation(latitude: Double, dayOfYear: Int): Double {
        val phi = latitude * PI / 180
        val j = dayOfYear.toDouble()
        val dr = 1 + 0.033 * cos(2 * PI * j / 365)
        val delta = 0.409 * sin(2 * PI * j / 365 - 1.39)
        val ws = acos(max(-1.0, min(1.0, -tan(phi) * tan(delta))))
        val ra = (24 * 60 / PI) * SOLAR_CONSTANT * dr * (ws * sin(phi) * sin(delta) + cos(phi) * cos(delta) * sin(ws))
        return max(0.0, ra)
    }

    /**
     * FAO-56 Hargreaves reference evapotranspiration.
     * @return ET₀ in mm/day to 0.1, ≥ 0.
     */
    fun hargreavesET0(minC: Double, maxC: Double, latitude: Double, dayOfYear: Int): Double {
        val ra = MJ_TO_MM * extraterrestrialRadiation(latitude, dayOfYear)
        val spread = max(0.0, maxC - minC)
        val mean = (minC + maxC) / 2
        return roundHalfAwayFromZero(max(0.0, 0.0023 * (mean + 17.8) * sqrt(spread) * ra) * 10) / 10
    }
}
