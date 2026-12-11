package org.davemercer.sensecapweather.models

import androidx.annotation.StringRes
import org.davemercer.sensecapweather.R
import kotlin.math.floor

/**
 * How one measurement is labelled and drawn.
 * @property labelRes the tile title; for an unrecognised ID it's a "Measurement %1$s" format.
 * @property labelArg the format argument for [labelRes] (the ID), or null when it takes none.
 * @property unit SenseCAP's own unit for it ("" for none).
 * @property icon which icon the UI draws for it.
 */
data class MeasurementDisplay(
    @StringRes val labelRes: Int,
    val labelArg: String?,
    val unit: String,
    val icon: MeasurementIcon,
)

/** The icons tiles use; ui/Icons.kt maps each to a Material symbol (the iOS app uses SF Symbols). */
enum class MeasurementIcon { THERMOMETER, HUMIDITY, SUN, AIR, GAUGE, DROP, COMPASS, WIND, RAIN, UV, UNKNOWN }

/** UV Index risk tiers and the severity colour each gets. */
enum class UVRisk(@StringRes val labelRes: Int, val severity: Severity) {
    LOW(R.string.uv_low, Severity.GOOD),
    MODERATE(R.string.uv_moderate, Severity.WARNING),
    HIGH(R.string.uv_high, Severity.SERIOUS),
    VERY_HIGH(R.string.uv_very_high, Severity.CRITICAL),
    EXTREME(R.string.uv_extreme, Severity.CRITICAL),
}

/**
 * The measurement table — a port of ios/SenseCAP_Weather/Models/Measurement.swift
 * (`MeasurementInfo`), which mirrors apache/cgi-bin/_measurements.py.
 */
object MeasurementInfo {
    /** Every measurement_id this app recognises. */
    private val all: Map<String, MeasurementDisplay> = mapOf(
        "4097" to MeasurementDisplay(R.string.measurement_temperature, null, "°C", MeasurementIcon.THERMOMETER),
        "4098" to MeasurementDisplay(R.string.measurement_humidity, null, "%", MeasurementIcon.HUMIDITY),
        "4099" to MeasurementDisplay(R.string.measurement_light_intensity, null, "Lux", MeasurementIcon.SUN),
        "4100" to MeasurementDisplay(R.string.measurement_co2, null, "ppm", MeasurementIcon.AIR),
        "4101" to MeasurementDisplay(R.string.measurement_barometric_pressure, null, "Pa", MeasurementIcon.GAUGE),
        "4102" to MeasurementDisplay(R.string.measurement_soil_temperature, null, "°C", MeasurementIcon.THERMOMETER),
        "4103" to MeasurementDisplay(R.string.measurement_soil_moisture, null, "%", MeasurementIcon.DROP),
        "4104" to MeasurementDisplay(R.string.measurement_wind_direction, null, "°", MeasurementIcon.COMPASS),
        "4105" to MeasurementDisplay(R.string.measurement_wind_speed, null, "m/s", MeasurementIcon.WIND),
        "4113" to MeasurementDisplay(R.string.measurement_rainfall_hourly, null, "mm/hour", MeasurementIcon.RAIN),
        "4124" to MeasurementDisplay(R.string.measurement_water_temperature, null, "°C", MeasurementIcon.THERMOMETER),
        "4190" to MeasurementDisplay(R.string.measurement_uv_index, null, "", MeasurementIcon.UV),
        "4191" to MeasurementDisplay(R.string.measurement_peak_wind_gust, null, "m/s", MeasurementIcon.WIND),
        "4202" to MeasurementDisplay(R.string.measurement_dew_point, null, "°C", MeasurementIcon.THERMOMETER),
        "4203" to MeasurementDisplay(R.string.measurement_temperature, null, "°C", MeasurementIcon.THERMOMETER),
        "4213" to MeasurementDisplay(R.string.measurement_rain_last_24h, null, "mm", MeasurementIcon.RAIN),
    )

    /** The default tile order; IDs not listed follow, ordered by ID. Same order as iOS. */
    private val priority = listOf(
        "4097", "4113", "4105", "4213", "4191", "4098",
        "4101", "4104", "4099", "4190", "4100", "4202",
    )

    /**
     * Where a measurement sorts by default.
     * @param measurementID any measurement_id.
     * @return its index in the priority list (or the list's size when unlisted).
     */
    fun priorityIndex(measurementID: String): Int = priority.indexOf(measurementID).let { if (it < 0) priority.size else it }

    /** Orders measurement IDs by priority, then by ID. */
    val sortComparator: Comparator<String> = compareBy<String>({ priorityIndex(it) }, { it })

    /**
     * @param measurementID any measurement_id.
     * @return its display info, or a generic "Measurement <id>" entry with no unit when unrecognised.
     */
    fun info(measurementID: String): MeasurementDisplay =
        all[measurementID] ?: MeasurementDisplay(R.string.measurement_unknown, measurementID, "", MeasurementIcon.UNKNOWN)

    /** The 16 compass points, clockwise from north; kept in English (forecast parsing compares them). */
    val compassPoints = listOf(
        "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
    )

    /**
     * The 16-point compass label for a bearing.
     * @param degrees any bearing in degrees (wrapped into 0…360, negatives allowed).
     * @return one of [compassPoints], e.g. "N", "WSW".
     */
    fun compassLabel(degrees: Double): String {
        val normalized = degrees % 360
        val positive = if (normalized < 0) normalized + 360 else normalized
        val index = floor(positive / 22.5 + 0.5).toInt() % 16
        return compassPoints[index]
    }

    /** String resources for each compass point, for display (W is O in French, and so on). */
    private val compassRes = mapOf(
        "N" to R.string.compass_n, "NNE" to R.string.compass_nne, "NE" to R.string.compass_ne,
        "ENE" to R.string.compass_ene, "E" to R.string.compass_e, "ESE" to R.string.compass_ese,
        "SE" to R.string.compass_se, "SSE" to R.string.compass_sse, "S" to R.string.compass_s,
        "SSW" to R.string.compass_ssw, "SW" to R.string.compass_sw, "WSW" to R.string.compass_wsw,
        "W" to R.string.compass_w, "WNW" to R.string.compass_wnw, "NW" to R.string.compass_nw,
        "NNW" to R.string.compass_nnw,
    )

    /**
     * @param point an English compass point.
     * @return its string resource, or null when [point] isn't one (show it as-is then).
     */
    @StringRes fun compassPointRes(point: String): Int? = compassRes[point]

    /**
     * @param value a UV Index reading (≥ 0).
     * @return its tier: < 3 Low, < 6 Moderate, < 8 High, < 11 Very High, else Extreme.
     */
    fun uvRisk(value: Double): UVRisk = when {
        value < 3 -> UVRisk.LOW
        value < 6 -> UVRisk.MODERATE
        value < 8 -> UVRisk.HIGH
        value < 11 -> UVRisk.VERY_HIGH
        else -> UVRisk.EXTREME
    }
}
