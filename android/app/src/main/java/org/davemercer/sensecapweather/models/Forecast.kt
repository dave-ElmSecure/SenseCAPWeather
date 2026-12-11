package org.davemercer.sensecapweather.models

import org.davemercer.sensecapweather.formatting.SpeedUnit
import org.davemercer.sensecapweather.formatting.TemperatureUnit
import org.davemercer.sensecapweather.formatting.UnitConversion
import org.davemercer.sensecapweather.formatting.roundHalfAwayFromZero
import androidx.annotation.StringRes
import java.time.Instant

/** Forecast condition icons; ui/Icons.kt maps each to a Material symbol. Port of the Swift `WeatherIconKey`. */
enum class WeatherIconKey {
    STORM, SNOW, RAIN, FOG, CLOUD, CLOUD_MOON, CLOUD_SUN, SUN, MOON;

    companion object {
        /**
         * Maps NWS's free-text `shortForecast` to an icon by keyword, in priority order.
         * @param shortForecast e.g. "Partly Sunny".
         * @param isDaytime picks sun vs moon variants.
         * @return the icon.
         */
        fun forCondition(shortForecast: String, isDaytime: Boolean): WeatherIconKey {
            val text = shortForecast.lowercase()
            fun matches(vararg keywords: String) = keywords.any { text.contains(it) }
            return when {
                matches("thunderstorm", "tstorm") -> STORM
                matches("snow", "sleet", "flurries", "blizzard", "ice") -> SNOW
                matches("rain", "showers", "drizzle") -> RAIN
                matches("fog", "haze", "mist", "smoke") -> FOG
                matches("cloudy", "overcast") -> if (isDaytime) CLOUD else CLOUD_MOON
                matches("partly", "mostly sunny", "mostly clear") -> if (isDaytime) CLOUD_SUN else CLOUD_MOON
                else -> if (isDaytime) SUN else MOON
            }
        }

        /**
         * Maps an Open-Meteo WMO weather code to an icon.
         * @param code WMO code (0–99).
         * @param isDaytime picks sun vs moon variants.
         * @return the icon; unrecognised codes fall back to clear.
         */
        fun forWMOCode(code: Int, isDaytime: Boolean): WeatherIconKey = when (code) {
            95, 96, 99 -> STORM
            71, 73, 75, 77, 85, 86 -> SNOW
            51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82 -> RAIN
            45, 48 -> FOG
            3 -> if (isDaytime) CLOUD else CLOUD_MOON
            2 -> if (isDaytime) CLOUD_SUN else CLOUD_MOON
            else -> if (isDaytime) SUN else MOON
        }
    }
}

/** Converts forecast values (always °F and mph text) to the user's units at display time. */
object ForecastUnitConversion {
    /** Matches each number in a wind text such as "5 to 10 mph". */
    private val NUMBER = Regex("""\d+(?:\.\d+)?""")

    /** Matches the "mph" unit, any case. */
    private val MPH = Regex("(?i)mph")

    /**
     * @param value the forecast temperature, or null.
     * @param nwsUnit "F" or "C".
     * @param unit the user's unit.
     * @return the whole-degree value in [unit], or null.
     */
    fun convertTemperature(value: Int?, nwsUnit: String, unit: TemperatureUnit): Int? {
        value ?: return null
        val celsius = if (nwsUnit.uppercase() == "C") value.toDouble() else UnitConversion.fahrenheitToCelsius(value.toDouble())
        return roundHalfAwayFromZero(unit.convert(celsius)).toInt()
    }

    /**
     * Rewrites each mph number in a wind text in [unit], rounded to whole numbers, and swaps the unit.
     * @param text e.g. "5 to 10 mph", or null.
     * @param unit the user's unit; mph leaves the text untouched.
     * @return the converted text, or null.
     */
    fun convertWindText(text: String?, unit: SpeedUnit): String? {
        if (text == null || unit == SpeedUnit.MPH) return text
        val numbers = NUMBER.replace(text) { match ->
            val mph = match.value.toDoubleOrNull() ?: return@replace match.value
            roundHalfAwayFromZero(unit.convert(UnitConversion.mphToMps(mph))).toLong().toString()
        }
        return MPH.replace(numbers, unit.symbol)
    }
}

/**
 * One hour of forecast.
 * @property temperature whole degrees in [unit], or null.
 * @property unit "F" (NWS and Open-Meteo are both requested in °F).
 * @property pop precipitation chance 0…100 %, or null.
 * @property windSpeed free text in mph, e.g. "5 to 10 mph", or null.
 * @property windDirection a compass point, or null.
 * @property windGust free text in mph, or null.
 * @property shortForecastRes a translated condition (Open-Meteo), shown instead of [shortForecast]
 *   (English NWS text) when set.
 */
data class HourlyForecastPeriod(
    val time: Instant,
    val temperature: Int?,
    val unit: String,
    val iconKey: WeatherIconKey,
    val shortForecast: String,
    val pop: Int?,
    val windSpeed: String?,
    val windDirection: String?,
    val windGust: String?,
    @StringRes val shortForecastRes: Int? = null,
)

/**
 * One day of forecast (NWS day/night periods paired into a high and low).
 * @property date the day (its daytime period's start).
 * @property high/low whole degrees in [unit], or null.
 * @property iconSet internal to NWSClient's day/night pairing: whether a period has set the icon yet.
 */
data class DailyForecastPeriod(
    val date: Instant,
    val high: Int?,
    val low: Int?,
    val unit: String,
    val iconKey: WeatherIconKey,
    val shortForecast: String,
    val windSpeed: String?,
    val windDirection: String?,
    val windGust: String?,
    @StringRes val shortForecastRes: Int? = null,
    val iconSet: Boolean = true,
)
