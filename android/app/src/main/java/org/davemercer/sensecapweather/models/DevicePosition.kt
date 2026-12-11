package org.davemercer.sensecapweather.models

/**
 * The station's registered position on SenseCAP (from `view_devices`) — the one source of truth
 * for the forecast, Air Quality, NWS alerts, Sun & Moon and radar. Port of DevicePosition.swift.
 * @property latitude degrees north, -90…90.
 * @property longitude degrees east, -180…180.
 */
data class DevicePosition(val latitude: Double, val longitude: Double)

/**
 * What one `view_devices` call returns about the station.
 * @property position its SenseCAP position.
 * @property name its display name, or null when SenseCAP has none (the subtitle is then left blank).
 */
data class DeviceInfo(val position: DevicePosition, val name: String?)
