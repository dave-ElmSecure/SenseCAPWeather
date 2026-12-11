package org.davemercer.sensecapweather.models

import androidx.annotation.StringRes
import org.davemercer.sensecapweather.R
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlin.math.abs

/**
 * The Air Quality tile's current reading (Open-Meteo) — a port of ios/SenseCAP_Weather/Models/AirQuality.swift.
 * @property aqi US AQI, ≥ 0.
 * @property pm2_5 PM2.5 in µg/m³, or null when not reported.
 * @property pm10 PM10 in µg/m³, or null when not reported.
 * @property time the hour the reading is for.
 */
data class AirQualityReading(val aqi: Int, val pm2_5: Double?, val pm10: Double?, val time: Instant)

/** The six US AQI categories and their badge colours. */
enum class AQIRisk(@StringRes val labelRes: Int, val severity: Severity) {
    GOOD(R.string.aqi_good, Severity.GOOD),
    MODERATE(R.string.aqi_moderate, Severity.WARNING),
    UNHEALTHY_SENSITIVE(R.string.aqi_unhealthy_sensitive, Severity.SERIOUS),
    UNHEALTHY(R.string.aqi_unhealthy, Severity.CRITICAL),
    VERY_UNHEALTHY(R.string.aqi_very_unhealthy, Severity.CRITICAL),
    HAZARDOUS(R.string.aqi_hazardous, Severity.CRITICAL);

    companion object {
        /**
         * @param aqi a US AQI value.
         * @return ≤ 50 Good, ≤ 100 Moderate, ≤ 150 USG, ≤ 200 Unhealthy, ≤ 300 Very Unhealthy, else Hazardous.
         */
        fun tier(aqi: Int): AQIRisk = when {
            aqi < 51 -> GOOD
            aqi < 101 -> MODERATE
            aqi < 151 -> UNHEALTHY_SENSITIVE
            aqi < 201 -> UNHEALTHY
            aqi < 301 -> VERY_UNHEALTHY
            else -> HAZARDOUS
        }
    }
}

/**
 * Open-Meteo's AQI forecast, for the forecast cards.
 * @property hourly US AQI by the hour's epoch milliseconds.
 * @property daily the day's maximum US AQI by local date "yyyy-MM-dd".
 */
data class AQIForecast(val hourly: Map<Long, Int>, val daily: Map<String, Int>) {
    /**
     * @param time the forecast hour.
     * @param toleranceSeconds how far away the nearest hourly value may be (default 30 minutes).
     * @return the nearest hourly AQI within the tolerance, or null.
     */
    fun nearestHourlyAQI(time: Instant, toleranceSeconds: Long = 30 * 60): Int? {
        val ms = time.toEpochMilli()
        hourly[ms]?.let { return it }
        val best = hourly.minByOrNull { abs(it.key - ms) } ?: return null
        return if (abs(best.key - ms) <= toleranceSeconds * 1000) best.value else null
    }

    /**
     * @param time any moment of the day.
     * @param zone the time zone days are counted in (the device's).
     * @return that local day's AQI, or null when the forecast doesn't reach it.
     */
    fun dailyAQI(time: Instant, zone: ZoneId = ZoneId.systemDefault()): Int? = daily[dateKey(time, zone)]

    companion object {
        /** No forecast. */
        val EMPTY = AQIForecast(emptyMap(), emptyMap())

        /** The daily map's key format. */
        private val KEY_FORMAT: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd")

        /**
         * @return [time]'s local date in [zone], as "yyyy-MM-dd".
         */
        fun dateKey(time: Instant, zone: ZoneId = ZoneId.systemDefault()): String = KEY_FORMAT.format(time.atZone(zone))
    }
}
