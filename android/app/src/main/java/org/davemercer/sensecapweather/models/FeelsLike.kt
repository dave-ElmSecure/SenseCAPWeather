package org.davemercer.sensecapweather.models

import kotlin.math.abs
import kotlin.math.pow
import kotlin.math.sqrt
import org.davemercer.sensecapweather.formatting.roundHalfAwayFromZero

/**
 * The Temperature tile's "Feels like" line — a port of ios/SenseCAP_Weather/Models/FeelsLike.swift,
 * using the National Weather Service formulas.
 */
object FeelsLike {
    /** The line is shown only when it differs from the air temperature by at least this many °F. */
    const val MINIMUM_DIFFERENCE_F = 1.0

    /**
     * Wind chill at or below 50 °F with wind ≥ 3 mph; heat index at or above 80 °F.
     * @param airC air temperature, °C.
     * @param humidity relative humidity, 0…100 %, or null when unknown.
     * @param windMetersPerSecond wind speed, m/s, or null when unknown.
     * @return the feels-like temperature in °C rounded to 0.1, or null when neither formula applies
     *   or the result is within 1 °F of the air temperature.
     */
    fun temperatureC(airC: Double, humidity: Double?, windMetersPerSecond: Double?): Double? {
        val tempF = airC * 9 / 5 + 32
        var feelsF: Double? = null
        if (tempF <= 50) {
            if (windMetersPerSecond != null) {
                val windMph = windMetersPerSecond * 2.236936
                if (windMph >= 3) {
                    val v = windMph.pow(0.16)
                    feelsF = 35.74 + 0.6215 * tempF - 35.75 * v + 0.4275 * tempF * v
                }
            }
        } else if (tempF >= 80 && humidity != null) {
            feelsF = heatIndexF(tempF, humidity)
        }
        val feels = feelsF ?: return null
        if (abs(feels - tempF) < MINIMUM_DIFFERENCE_F) return null
        return roundHalfAwayFromZero(((feels - 32) * 5 / 9) * 10) / 10
    }

    /**
     * NWS heat index: the simple formula, or the Rothfusz regression with NWS's adjustments once the
     * simple result averaged with the temperature reaches 80 °F.
     * @param t air temperature, °F.
     * @param rh relative humidity, 0…100 %.
     * @return the heat index, °F.
     */
    fun heatIndexF(t: Double, rh: Double): Double {
        val simple = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094)
        if ((simple + t) / 2 < 80) return simple
        var hi = -42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh -
            0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh +
            0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh
        if (rh < 13 && t >= 80 && t <= 112) {
            hi -= ((13 - rh) / 4) * sqrt((17 - abs(t - 95)) / 17)
        } else if (rh > 85 && t >= 80 && t <= 87) {
            hi += ((rh - 85) / 10) * ((87 - t) / 5)
        }
        return hi
    }
}
