package org.davemercer.sensecapweather.networking

import okhttp3.OkHttpClient
import org.davemercer.sensecapweather.models.DailyForecastPeriod
import org.davemercer.sensecapweather.models.HourlyForecastPeriod
import org.davemercer.sensecapweather.models.WeatherIconKey
import org.json.JSONObject
import java.time.Instant
import java.time.OffsetDateTime

/**
 * The National Weather Service forecast API (api.weather.gov, US only) — a port of
 * ios/SenseCAP_Weather/Networking/NWSClient.swift. Two steps: /points/{lat},{lon} gives the grid's
 * forecast URLs, then those are fetched. Callers use [ForecastService], which falls back to Open-Meteo.
 * @param http the OkHttp client.
 * @param baseUrl the API root (tests override it).
 */
class NWSClient(private val http: OkHttpClient = Http.client, private val baseUrl: String = HOST) {
    /**
     * @param hours how many hourly periods to return (≥ 1).
     * @return up to [hours] periods, earliest first.
     * @throws ServiceException on failure (NoForecastForLocation outside NWS coverage).
     */
    suspend fun fetchHourly(latitude: Double, longitude: Double, hours: Int = 24): List<HourlyForecastPeriod> {
        val (_, hourlyUrl) = gridUrls(latitude, longitude)
        return periods(hourlyUrl).take(hours).mapNotNull { period ->
            val time = parseTime(period.opt("startTime")) ?: return@mapNotNull null
            val isDaytime = period.opt("isDaytime") as? Boolean ?: true
            val shortForecast = period.opt("shortForecast") as? String ?: ""
            HourlyForecastPeriod(
                time = time,
                temperature = (period.opt("temperature") as? Number)?.toInt(),
                unit = period.opt("temperatureUnit") as? String ?: "F",
                iconKey = WeatherIconKey.forCondition(shortForecast, isDaytime),
                shortForecast = shortForecast,
                pop = (period.optJSONObject("probabilityOfPrecipitation")?.opt("value") as? Number)?.toInt(),
                windSpeed = period.opt("windSpeed") as? String,
                windDirection = period.opt("windDirection") as? String,
                windGust = period.opt("windGust") as? String,
            )
        }
    }

    /**
     * Pairs NWS's day/night periods by calendar date into daily highs and lows; the daytime period
     * supplies the icon, text and wind, the night's only when there's no daytime period (today's
     * evening).
     * @param days how many days to return.
     * @return up to [days] days, earliest first.
     */
    suspend fun fetchDaily(latitude: Double, longitude: Double, days: Int = 7): List<DailyForecastPeriod> {
        val (forecastUrl, _) = gridUrls(latitude, longitude)
        val buckets = LinkedHashMap<String, DailyForecastPeriod>()
        for (period in periods(forecastUrl)) {
            val startTime = period.opt("startTime") as? String ?: continue
            val time = parseTime(startTime) ?: continue
            val key = startTime.take(10)
            val isDaytime = period.opt("isDaytime") as? Boolean ?: true
            val shortForecast = period.opt("shortForecast") as? String ?: ""
            val temperature = (period.opt("temperature") as? Number)?.toInt()
            val unit = period.opt("temperatureUnit") as? String ?: "F"
            val bucket = buckets.getOrPut(key) {
                DailyForecastPeriod(time, null, null, "F", WeatherIconKey.SUN, "", null, null, null, iconSet = false)
            }
            val wind = Triple(period.opt("windSpeed") as? String, period.opt("windDirection") as? String, period.opt("windGust") as? String)
            buckets[key] = if (isDaytime) {
                bucket.copy(
                    high = temperature, unit = unit, iconKey = WeatherIconKey.forCondition(shortForecast, true),
                    shortForecast = shortForecast, windSpeed = wind.first, windDirection = wind.second, windGust = wind.third, iconSet = true,
                )
            } else if (!bucket.iconSet) {
                bucket.copy(
                    low = temperature, unit = unit, iconKey = WeatherIconKey.forCondition(shortForecast, false),
                    shortForecast = shortForecast, windSpeed = wind.first, windDirection = wind.second, windGust = wind.third, iconSet = true,
                )
            } else {
                bucket.copy(low = temperature)
            }
        }
        return buckets.values.take(days)
    }

    /** The `properties.periods` array at [url]. */
    private suspend fun periods(url: String): List<JSONObject> {
        val periods = fetchJSON(url).optJSONObject("properties")?.optJSONArray("periods") ?: throw ServiceException.Malformed()
        return (0 until periods.length()).mapNotNull { periods.optJSONObject(it) }
    }

    /** The grid's (forecast, hourly) URLs for a position. */
    private suspend fun gridUrls(latitude: Double, longitude: Double): Pair<String, String> {
        val props = fetchJSON("$baseUrl/points/$latitude,$longitude").optJSONObject("properties")
        val forecast = props?.opt("forecast") as? String
        val hourly = props?.opt("forecastHourly") as? String
        if (forecast == null || hourly == null) throw ServiceException.NoForecastForLocation()
        return forecast to hourly
    }

    /** GETs [url] with NWS's required headers and parses the JSON object. */
    private suspend fun fetchJSON(url: String): JSONObject =
        parseObject(fetchText(http, url, mapOf("User-Agent" to NWS_USER_AGENT, "Accept" to "application/geo+json")).second)

    companion object {
        /** NWS API root. */
        const val HOST = "https://api.weather.gov"

        /** Parses an NWS time with offset, e.g. "2024-01-01T06:00:00-08:00". */
        fun parseTime(value: Any?): Instant? = (value as? String)?.let { runCatching { OffsetDateTime.parse(it).toInstant() }.getOrNull() }
    }
}
