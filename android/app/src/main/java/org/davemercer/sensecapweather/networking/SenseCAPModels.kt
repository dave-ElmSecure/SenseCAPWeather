package org.davemercer.sensecapweather.networking

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * `view_latest_telemetry_data`'s response — the one regularly shaped SenseCAP response, so it's
 * decoded with kotlinx.serialization (port of ios/SenseCAP_Weather/Networking/SenseCAPModels.swift).
 * @property code "0" on success; anything else is an app-level error described by [msg].
 */
@Serializable
data class LatestTelemetryResponse(val code: String, val msg: String? = null, val data: List<ChannelData>? = null)

/** One channel of readings. */
@Serializable
data class ChannelData(
    @SerialName("channel_index") val channelIndex: Int? = null,
    val points: List<TelemetryPoint>? = null,
)

/**
 * One measurement's latest reading.
 * @property measurementValue the raw value, or null when SenseCAP has none.
 * @property time ISO 8601, e.g. "2024-01-01T00:00:00.000Z".
 */
@Serializable
data class TelemetryPoint(
    @SerialName("measurement_value") val measurementValue: Double? = null,
    @SerialName("measurement_id") val measurementId: String,
    val time: String,
)
