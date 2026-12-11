package org.davemercer.sensecapweather.formatting

import androidx.annotation.StringRes
import org.davemercer.sensecapweather.R

/**
 * The user-selectable display units — a port of ios/SenseCAP_Weather/Formatting/UnitPreferences.swift.
 * Each enum's [storageValue] is the Swift enum's raw value, so stored settings use the same strings
 * on every platform; [labelRes] is the picker label, [symbol] the short suffix after a value.
 */
enum class TemperatureUnit(val storageValue: String, @StringRes val labelRes: Int, val symbol: String) {
    CELSIUS("celsius", R.string.unit_celsius, "°C"),
    FAHRENHEIT("fahrenheit", R.string.unit_fahrenheit, "°F");

    /**
     * Converts SenseCAP's raw Celsius to this unit.
     * @param celsius temperature in °C.
     * @return the value in this unit (°F rounded to 0.1).
     */
    fun convert(celsius: Double): Double = when (this) {
        CELSIUS -> celsius
        FAHRENHEIT -> UnitConversion.celsiusToFahrenheit(celsius)
    }

    companion object {
        /**
         * Looks a stored value back up.
         * @param value a [storageValue], or null/unknown.
         * @return the matching unit, else the default (Fahrenheit).
         */
        fun fromStorage(value: String?): TemperatureUnit = entries.firstOrNull { it.storageValue == value } ?: UnitPreferences.DEFAULT.temperature
    }
}

/** Display unit for Barometric Pressure ("4101"); SenseCAP reports pascals, which isn't offered itself. */
enum class PressureUnit(val storageValue: String, @StringRes val labelRes: Int, val symbol: String) {
    IN_HG("inHg", R.string.unit_inhg, "inHg"),
    MM_HG("mmHg", R.string.unit_mmhg, "mmHg"),
    HPA("hPa", R.string.unit_hpa, "hPa");

    /**
     * Converts SenseCAP's raw pascals to this unit.
     * @param pascals pressure in Pa.
     * @return the value in this unit.
     */
    fun convert(pascals: Double): Double = when (this) {
        IN_HG -> UnitConversion.pascalsToInHg(pascals)
        MM_HG -> UnitConversion.pascalsToMmHg(pascals)
        HPA -> UnitConversion.pascalsToHPa(pascals)
    }

    companion object {
        /**
         * @param value a [storageValue], or null/unknown.
         * @return the matching unit, else the default (inHg).
         */
        fun fromStorage(value: String?): PressureUnit = entries.firstOrNull { it.storageValue == value } ?: UnitPreferences.DEFAULT.pressure
    }
}

/**
 * Display unit for Wind Speed / Peak Wind Gust ("4105"/"4191"); SenseCAP reports m/s.
 * [SMOOTS_PER_FORTNIGHT] is the whimsical option the other platforms offer too.
 */
enum class SpeedUnit(val storageValue: String, @StringRes val labelRes: Int, val symbol: String) {
    METERS_PER_SECOND("metersPerSecond", R.string.unit_mps, "m/s"),
    KNOTS("knots", R.string.unit_knots, "kn"),
    MPH("mph", R.string.unit_mph, "mph"),
    KPH("kph", R.string.unit_kph, "km/h"),
    SMOOTS_PER_FORTNIGHT("smootsPerFortnight", R.string.unit_smoots, "s/f");

    /**
     * Converts SenseCAP's raw m/s to this unit.
     * @param metersPerSecond speed in m/s.
     * @return the value in this unit.
     */
    fun convert(metersPerSecond: Double): Double = when (this) {
        METERS_PER_SECOND -> metersPerSecond
        KNOTS -> UnitConversion.mpsToKnots(metersPerSecond)
        MPH -> UnitConversion.mpsToMph(metersPerSecond)
        KPH -> UnitConversion.mpsToKph(metersPerSecond)
        SMOOTS_PER_FORTNIGHT -> UnitConversion.mpsToSmootsPerFortnight(metersPerSecond)
    }

    companion object {
        /**
         * @param value a [storageValue], or null/unknown.
         * @return the matching unit, else the default (knots).
         */
        fun fromStorage(value: String?): SpeedUnit = entries.firstOrNull { it.storageValue == value } ?: UnitPreferences.DEFAULT.speed
    }
}

/**
 * Sorts unit options alphabetically by their (localised) label, case-insensitively — what the
 * Units settings page lists, independent of declaration order.
 * @param units the options to sort.
 * @param label resolves an option to its label in the current language.
 * @return a new, sorted list.
 */
fun <T : Any> sortedByLabel(units: List<T>, label: (T) -> String): List<T> =
    units.sortedWith(compareBy(String.CASE_INSENSITIVE_ORDER) { label(it) })

/** The settings keys the unit choices are stored under — the same names as the iOS `@AppStorage` keys. */
object UnitPreferenceKeys {
    /** Key of the temperature unit (a [TemperatureUnit] storage value). */
    const val TEMPERATURE = "unitTemperature"

    /** Key of the pressure unit (a [PressureUnit] storage value). */
    const val PRESSURE = "unitPressure"

    /** Key of the wind-speed unit (a [SpeedUnit] storage value). */
    const val SPEED = "unitSpeed"
}

/** The three unit choices bundled together. Defaults are °F / inHg / knots, as on every platform. */
data class UnitPreferences(
    val temperature: TemperatureUnit,
    val pressure: PressureUnit,
    val speed: SpeedUnit,
) {
    companion object {
        /** A fresh install's units. */
        val DEFAULT = UnitPreferences(TemperatureUnit.FAHRENHEIT, PressureUnit.IN_HG, SpeedUnit.KNOTS)
    }
}
