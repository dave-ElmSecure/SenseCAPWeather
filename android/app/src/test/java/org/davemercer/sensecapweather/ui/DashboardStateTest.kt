package org.davemercer.sensecapweather.ui

import org.davemercer.sensecapweather.models.AirQualityReading
import org.davemercer.sensecapweather.models.DevicePosition
import org.davemercer.sensecapweather.models.NWSAlert
import org.davemercer.sensecapweather.models.NWSAlertSeverity
import org.davemercer.sensecapweather.models.ValueRange
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

/** Review Focus #2: a station with no position (or whose device info can't be fetched) shows no position-dependent data. */
class DashboardStateTest {
    /** A state as left by a previous station that had a position, alerts and Air Quality. */
    private val previousStation = DashboardState(
        airQuality = AirQualityReading(42, 10.0, 20.0, Instant.EPOCH),
        airQualityExtremes = ValueRange(10.0, 50.0),
        position = DevicePosition(40.0, -75.0),
        deviceName = "Old Station",
        alerts = listOf(NWSAlert("1", "Flood Warning", "h", NWSAlertSeverity.SEVERE, null, null, "s", "a", "d", "i")),
        alertsError = "x",
    )

    @Test
    fun withoutPositionClearsEveryPositionDependentValue() {
        val s = previousStation.withoutPosition()
        assertNull(s.airQuality)
        assertNull(s.airQualityExtremes)
        assertNull(s.position)
        assertNull(s.deviceName)
        assertTrue(s.alerts.isEmpty())
        assertNull(s.alertsError)
    }

    @Test
    fun withoutPositionKeepsTheReadings() {
        val withError = previousStation.copy(error = "readings failed")
        assertEquals("readings failed", withError.withoutPosition().error)
    }
}
