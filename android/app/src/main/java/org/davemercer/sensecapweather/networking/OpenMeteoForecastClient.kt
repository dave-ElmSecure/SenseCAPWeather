package org.davemercer.sensecapweather.networking

import androidx.annotation.StringRes
import okhttp3.OkHttpClient
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.formatting.roundHalfAwayFromZero
import org.davemercer.sensecapweather.models.DailyForecastPeriod
import org.davemercer.sensecapweather.models.HourlyForecastPeriod
import org.davemercer.sensecapweather.models.MeasurementInfo
import org.davemercer.sensecapweather.models.WeatherIconKey
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant

/**
 * Open-Meteo's global forecast API (free, no key), the fallback when NWS can't answer — a port of
 * ios/SenseCAP_Weather/Networking/OpenMeteoForecastClient.swift. Requested in °F and mph so its
 * periods look like NWS's.
 * @param http the OkHttp client.
 * @param baseUrl the endpoint (tests override it).
 */
class OpenMeteoForecastClient(private val http: OkHttpClient = Http.client, private val baseUrl: String = HOST) {
    /**
     * @param hours how many hours to return.
     * @return up to [hours] hourly periods.
     * @throws ServiceException on failure or a missing required array.
     */
    suspend fun fetchHourly(latitude: Double, longitude: Double, hours: Int = 24): List<HourlyForecastPeriod> {
        val root = get(
            latitude, longitude,
            "hourly" to "temperature_2m,precipitation_probability,weather_code,is_day,wind_speed_10m,wind_gusts_10m,wind_direction_10m",
        )
        val hourly = root.optJSONObject("hourly") ?: throw ServiceException.Malformed()
        val times = hourly.required("time")
        val temperatures = hourly.required("temperature_2m")
        val codes = hourly.required("weather_code")
        val isDay = hourly.required("is_day")
        val pops = hourly.optJSONArray("precipitation_probability")
        val speeds = hourly.optJSONArray("wind_speed_10m")
        val gusts = hourly.optJSONArray("wind_gusts_10m")
        val directions = hourly.optJSONArray("wind_direction_10m")
        return (0 until times.length()).mapNotNull { i ->
            val time = (times.at(i) as? String)?.let(::parseOpenMeteoTime) ?: return@mapNotNull null
            val code = (codes.at(i) as? Number)?.toInt() ?: 0
            val daytime = ((isDay.at(i) as? Number)?.toInt() ?: 1) == 1
            val speed = (speeds.at(i) as? Number)?.toDouble()
            HourlyForecastPeriod(
                time = time,
                temperature = (temperatures.at(i) as? Number)?.toInt(),
                unit = "F",
                iconKey = WeatherIconKey.forWMOCode(code, daytime),
                shortForecast = "",
                pop = (pops.at(i) as? Number)?.toInt(),
                windSpeed = windText(speed),
                windDirection = (directions.at(i) as? Number)?.let { MeasurementInfo.compassLabel(it.toDouble()) },
                windGust = gustText((gusts.at(i) as? Number)?.toDouble(), speed),
                shortForecastRes = conditionRes(code),
            )
        }.take(hours)
    }

    /**
     * @param days how many days to return.
     * @return up to [days] daily periods, each dated noon UTC of its day.
     */
    suspend fun fetchDaily(latitude: Double, longitude: Double, days: Int = 7): List<DailyForecastPeriod> {
        val root = get(
            latitude, longitude,
            "daily" to "weather_code,temperature_2m_max,temperature_2m_min,wind_speed_10m_max,wind_gusts_10m_max,wind_direction_10m_dominant",
        )
        val daily = root.optJSONObject("daily") ?: throw ServiceException.Malformed()
        val times = daily.required("time")
        val highs = daily.required("temperature_2m_max")
        val lows = daily.required("temperature_2m_min")
        val codes = daily.required("weather_code")
        val speeds = daily.optJSONArray("wind_speed_10m_max")
        val gusts = daily.optJSONArray("wind_gusts_10m_max")
        val directions = daily.optJSONArray("wind_direction_10m_dominant")
        return (0 until times.length()).mapNotNull { i ->
            val date = (times.at(i) as? String)?.let { runCatching { Instant.parse("${it}T12:00:00Z") }.getOrNull() } ?: return@mapNotNull null
            val code = (codes.at(i) as? Number)?.toInt() ?: 0
            val speed = (speeds.at(i) as? Number)?.toDouble()
            DailyForecastPeriod(
                date = date,
                high = (highs.at(i) as? Number)?.toInt(),
                low = (lows.at(i) as? Number)?.toInt(),
                unit = "F",
                iconKey = WeatherIconKey.forWMOCode(code, true),
                shortForecast = "",
                windSpeed = windText(speed),
                windDirection = (directions.at(i) as? Number)?.let { MeasurementInfo.compassLabel(it.toDouble()) },
                windGust = gustText((gusts.at(i) as? Number)?.toDouble(), speed),
                shortForecastRes = conditionRes(code),
            )
        }.take(days)
    }

    /** A required array, or Malformed. */
    private fun JSONObject.required(key: String): JSONArray = optJSONArray(key) ?: throw ServiceException.Malformed()

    /** GETs the endpoint for a position in °F/mph/UTC with one extra parameter. */
    private suspend fun get(latitude: Double, longitude: Double, extra: Pair<String, String>): JSONObject {
        val url = urlWithQuery(
            baseUrl,
            listOf(
                "latitude" to "$latitude", "longitude" to "$longitude", extra,
                "temperature_unit" to "fahrenheit", "wind_speed_unit" to "mph", "forecast_days" to "7", "timezone" to "UTC",
            ),
        )
        return parseObject(fetchText(http, url, mapOf("Accept" to "application/json")).second)
    }

    companion object {
        /** Open-Meteo's forecast endpoint. */
        const val HOST = "https://api.open-meteo.com/v1/forecast"

        /** Gusts are shown only when at least this many mph above the sustained wind. */
        private const val GUST_MARGIN_MPH = 10

        /** "N mph", rounded, or null. */
        private fun windText(mph: Double?): String? = mph?.let { "${roundHalfAwayFromZero(it).toLong()} mph" }

        /** The gust as "N mph" when ≥ sustained + 10 mph, else null. */
        private fun gustText(mph: Double?, sustained: Double?): String? =
            if (mph != null && sustained != null && mph >= sustained + GUST_MARGIN_MPH) windText(mph) else null

        /**
         * @param code a WMO weather code.
         * @return its translated condition name.
         */
        @StringRes
        fun conditionRes(code: Int): Int = when (code) {
            0 -> R.string.condition_clear
            1 -> R.string.condition_mainly_clear
            2 -> R.string.condition_partly_cloudy
            3 -> R.string.condition_overcast
            45, 48 -> R.string.condition_fog
            51, 53, 55 -> R.string.condition_drizzle
            56, 57 -> R.string.condition_freezing_drizzle
            61, 63, 65 -> R.string.condition_rain
            66, 67 -> R.string.condition_freezing_rain
            71, 73, 75 -> R.string.condition_snow
            77 -> R.string.condition_snow_grains
            80, 81, 82 -> R.string.condition_rain_showers
            85, 86 -> R.string.condition_snow_showers
            95 -> R.string.condition_thunderstorm
            96, 99 -> R.string.condition_thunderstorm_hail
            else -> R.string.condition_mixed
        }
    }
}
