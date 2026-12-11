package org.davemercer.sensecapweather.models

import java.time.Instant
import kotlin.math.max

/**
 * What SenseCAP's `view_device_running_status` says about the station — a port of
 * ios/SenseCAP_Weather/Models/StationStatus.swift.
 * @property isOnline SenseCAP considers it online.
 * @property isBatteryLow SenseCAP flags its battery low.
 * @property batteryPercent battery level 0…100, or null when unknown.
 * @property reportIntervalMinutes how often it reports (> 0), or null when unknown.
 */
data class StationStatus(
    val isOnline: Boolean,
    val isBatteryLow: Boolean,
    val batteryPercent: Int?,
    val reportIntervalMinutes: Int?,
)

/** A problem the orange banner above the tiles reports. */
sealed class StationWarning {
    /** No new readings since [since]. */
    data class Stale(val since: Instant) : StationWarning()

    /** SenseCAP reports the station offline. */
    data object Offline : StationWarning()

    /** The battery is low; [percent] is its level, or null when unknown. */
    data class BatteryLow(val percent: Int?) : StationWarning()
}

/** Decides which station warnings apply. */
object StationHealth {
    /** Readings older than this many seconds are stale, at minimum (30 minutes). */
    private const val MINIMUM_STALE_SECONDS: Long = 30 * 60

    /**
     * @param status the station's status, or null when unknown.
     * @return 30 minutes, or 3 report intervals when that's longer, in seconds.
     */
    fun staleThresholdSeconds(status: StationStatus?): Long =
        max(MINIMUM_STALE_SECONDS, (status?.reportIntervalMinutes ?: 0) * 60L * 3)

    /**
     * Stale and offline never both appear (stale wins); battery low can accompany either.
     * @param latestReading the newest reading's time, or null when there are none.
     * @param status the station's status, or null when that request failed.
     * @param now the current time.
     * @return the warnings to show, in display order.
     */
    fun warnings(latestReading: Instant?, status: StationStatus?, now: Instant): List<StationWarning> {
        val result = mutableListOf<StationWarning>()
        if (latestReading != null && now.epochSecond - latestReading.epochSecond > staleThresholdSeconds(status)) {
            result.add(StationWarning.Stale(latestReading))
        } else if (status != null && !status.isOnline) {
            result.add(StationWarning.Offline)
        }
        if (status != null && status.isBatteryLow) result.add(StationWarning.BatteryLow(status.batteryPercent))
        return result
    }
}
