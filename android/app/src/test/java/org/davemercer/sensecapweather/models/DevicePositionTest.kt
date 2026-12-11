package org.davemercer.sensecapweather.models

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Port of ios/SenseCAP_WeatherTests/Models/DevicePositionTests.swift. */
class DevicePositionTest {
    @Test fun storesLatitudeAndLongitude() {
        val position = DevicePosition(47.6, -122.3)
        assertEquals(47.6, position.latitude, 0.0)
        assertEquals(-122.3, position.longitude, 0.0)
    }

    @Test fun deviceInfoNameCanBeNull() = assertNull(DeviceInfo(DevicePosition(1.0, 2.0), null).name)
    @Test fun deviceInfoCarriesName() = assertEquals("Backyard", DeviceInfo(DevicePosition(1.0, 2.0), "Backyard").name)
}
