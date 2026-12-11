package org.davemercer.sensecapweather.widget

import org.davemercer.sensecapweather.formatting.PressureUnit
import org.davemercer.sensecapweather.formatting.ReadingFormatter
import org.davemercer.sensecapweather.formatting.SpeedUnit
import org.davemercer.sensecapweather.formatting.TemperatureUnit
import org.davemercer.sensecapweather.formatting.UnitPreferences
import org.davemercer.sensecapweather.formatting.roundHalfAwayFromZero
import org.davemercer.sensecapweather.models.MeasurementInfo
import org.davemercer.sensecapweather.models.Reading
import org.json.JSONObject
import java.time.Instant
import java.util.Locale

/** Em dash for a missing value. */
private const val DASH = "—"

/**
 * What the home-screen widget shows — the Android counterpart of WeatherEntry in
 * ios/Widgets/Shared/WeatherWidget.swift.
 * @property values latest raw readings by measurement_id (4213 already the rolling 24-hour total).
 * @property readingTime the newest reading's time, or null.
 * @property units the display units chosen in Settings when the entry was made.
 * @property problem a set-up/connection problem, or null. With UNREACHABLE, [values] may still hold
 *   the last readings that did arrive, shown with a "can't reach" note.
 */
data class WidgetEntry(
    val values: Map<String, Double>,
    val readingTime: Instant?,
    val units: UnitPreferences,
    val problem: Problem? = null,
) {
    /** Why the widget has no readings: no credentials saved yet, or SenseCAP couldn't be reached. */
    enum class Problem { NOT_SET_UP, UNREACHABLE }

    /** A measurement in the chosen units, or a dash. */
    fun display(id: String): String =
        values[id]?.let { ReadingFormatter.displayString(id, it, MeasurementInfo.info(id).unit, units) } ?: DASH

    /** Whole-degree temperature, e.g. "18°". */
    val shortTemperature: String
        get() = values["4097"]?.let { "${roundHalfAwayFromZero(units.temperature.convert(it)).toInt()}°" } ?: DASH

    /**
     * Wind as "SW 11 km/h" (direction omitted when unknown).
     * @param compassPoint translates an English compass point.
     */
    fun wind(compassPoint: (String) -> String): String {
        val speed = values["4105"] ?: return DASH
        val direction = values["4104"]?.let { compassPoint(MeasurementInfo.compassLabel(it)) + " " }.orEmpty()
        return "$direction${String.format(Locale.ROOT, "%.0f", units.speed.convert(speed))} ${units.speed.symbol}"
    }

    /** Serialises for the widget's cache. */
    fun toJson(): String = JSONObject()
        .put("values", JSONObject(values.mapValues { it.value }))
        .put("readingTime", readingTime?.epochSecond ?: JSONObject.NULL)
        .put("temperature", units.temperature.storageValue)
        .put("pressure", units.pressure.storageValue)
        .put("speed", units.speed.storageValue)
        .put("problem", problem?.name ?: JSONObject.NULL)
        .toString()

    companion object {
        /**
         * @param readings the latest readings (rain already its rolling 24-hour total), at least one.
         * @param units the display units chosen in Settings.
         * @return an entry with every reading, timed by the newest.
         */
        fun fromReadings(readings: List<Reading>, units: UnitPreferences): WidgetEntry =
            WidgetEntry(readings.associate { it.measurementID to it.value }, readings.maxOfOrNull { it.time }, units)

        /**
         * A refresh failed: keep showing the last readings (marked unreachable) rather than blanking them.
         * @param previous the cached entry, or null when there is none.
         * @param units the display units chosen in Settings.
         * @return [previous]'s readings marked UNREACHABLE, or an empty UNREACHABLE entry if it had none.
         */
        fun afterFailure(previous: WidgetEntry?, units: UnitPreferences): WidgetEntry =
            if (previous != null && previous.values.isNotEmpty()) previous.copy(units = units, problem = Problem.UNREACHABLE)
            else WidgetEntry(emptyMap(), null, units, Problem.UNREACHABLE)

        /** @return the entry, or null when [text] isn't one. */
        fun fromJson(text: String): WidgetEntry? = runCatching {
            val o = JSONObject(text)
            val v = o.getJSONObject("values")
            WidgetEntry(
                values = v.keys().asSequence().associateWith { v.getDouble(it) },
                readingTime = if (o.isNull("readingTime")) null else Instant.ofEpochSecond(o.getLong("readingTime")),
                units = UnitPreferences(
                    TemperatureUnit.fromStorage(o.optString("temperature")),
                    PressureUnit.fromStorage(o.optString("pressure")),
                    SpeedUnit.fromStorage(o.optString("speed")),
                ),
                problem = if (o.isNull("problem")) null else Problem.valueOf(o.getString("problem")),
            )
        }.getOrNull()
    }
}
