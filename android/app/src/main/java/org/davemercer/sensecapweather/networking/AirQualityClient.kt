package org.davemercer.sensecapweather.networking

import okhttp3.OkHttpClient
import org.davemercer.sensecapweather.models.AQIForecast
import org.davemercer.sensecapweather.models.AirQualityReading
import org.davemercer.sensecapweather.models.AQIForecast.Companion.dateKey
import org.davemercer.sensecapweather.models.HistoryPoint
import org.davemercer.sensecapweather.models.HistoryRange
import java.time.Instant
import java.time.ZoneId

/**
 * Open-Meteo's Air Quality API (free, no key) — a port of
 * ios/SenseCAP_Weather/Networking/AirQualityClient.swift. Always located at the station's SenseCAP position.
 * @param http the OkHttp client.
 * @param baseUrl the endpoint (tests override it).
 */
class AirQualityClient(private val http: OkHttpClient = Http.client, private val baseUrl: String = HOST) {
    /**
     * The current US AQI, PM2.5 and PM10.
     * @return the reading.
     * @throws ServiceException on failure or a missing field.
     */
    suspend fun fetchCurrent(latitude: Double, longitude: Double): AirQualityReading {
        val root = get(latitude, longitude, listOf("current" to "us_aqi,pm2_5,pm10"))
        val current = root.optJSONObject("current") ?: throw ServiceException.Malformed()
        val aqi = (current.opt("us_aqi") as? Number)?.toInt() ?: throw ServiceException.Malformed()
        val time = (current.opt("time") as? String)?.let(::parseOpenMeteoTime) ?: throw ServiceException.Malformed()
        return AirQualityReading(aqi, (current.opt("pm2_5") as? Number)?.toDouble(), (current.opt("pm10") as? Number)?.toDouble(), time)
    }

    /**
     * 7 days of hourly AQI, plus each local day's maximum.
     * @param zone the zone days are counted in.
     * @return the forecast.
     */
    suspend fun fetchForecast(latitude: Double, longitude: Double, zone: ZoneId = ZoneId.systemDefault()): AQIForecast {
        val (times, values) = hourly(get(latitude, longitude, listOf("hourly" to "us_aqi", "forecast_days" to "7", "timezone" to "UTC")))
        val hourly = mutableMapOf<Long, Int>()
        val daily = mutableMapOf<String, Int>()
        for (i in 0 until times.length()) {
            val value = (values.at(i) as? Number)?.toInt() ?: continue
            val time = (times.at(i) as? String)?.let(::parseOpenMeteoTime) ?: continue
            hourly[time.toEpochMilli()] = value
            val key = dateKey(time, zone)
            daily[key] = maxOf(daily[key] ?: value, value)
        }
        return AQIForecast(hourly, daily)
    }

    /**
     * Hourly AQI history for the Air Quality chart.
     * @param range how far back.
     * @return points oldest first, within the range and not in the future.
     */
    suspend fun fetchHistory(latitude: Double, longitude: Double, range: HistoryRange): List<HistoryPoint> {
        val pastDays = when (range) {
            HistoryRange.DAY -> 2
            HistoryRange.WEEK -> 8
            HistoryRange.MONTH -> 31
        }
        val (times, values) = hourly(
            get(latitude, longitude, listOf("hourly" to "us_aqi", "past_days" to "$pastDays", "forecast_days" to "1", "timezone" to "UTC")),
        )
        val now = Instant.now()
        val start = now.minusSeconds(range.spanSeconds)
        val points = mutableListOf<HistoryPoint>()
        for (i in 0 until times.length()) {
            val value = (values.at(i) as? Number)?.toDouble() ?: continue
            val time = (times.at(i) as? String)?.let(::parseOpenMeteoTime) ?: continue
            if (time.isBefore(start) || time.isAfter(now)) continue
            points.add(HistoryPoint(time, value))
        }
        return points.sortedBy { it.date }
    }

    /** The `hourly.time` and `hourly.us_aqi` arrays, or Malformed. */
    private fun hourly(root: org.json.JSONObject): Pair<org.json.JSONArray, org.json.JSONArray> {
        val hourly = root.optJSONObject("hourly") ?: throw ServiceException.Malformed()
        val times = hourly.optJSONArray("time") ?: throw ServiceException.Malformed()
        val values = hourly.optJSONArray("us_aqi") ?: throw ServiceException.Malformed()
        return times to values
    }

    /** GETs the endpoint for a position with extra parameters. */
    private suspend fun get(latitude: Double, longitude: Double, extra: List<Pair<String, String>>): org.json.JSONObject {
        val url = urlWithQuery(baseUrl, listOf("latitude" to "$latitude", "longitude" to "$longitude") + extra)
        return parseObject(fetchText(http, url, mapOf("Accept" to "application/json")).second)
    }

    companion object {
        /** Open-Meteo's air-quality endpoint. */
        const val HOST = "https://air-quality-api.open-meteo.com/v1/air-quality"
    }
}
