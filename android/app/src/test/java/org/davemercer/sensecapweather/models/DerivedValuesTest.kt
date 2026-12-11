package org.davemercer.sensecapweather.models

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Port of ios/SenseCAP_WeatherTests/Models/DerivedValuesTests.swift (NWS charts, FAO-56 examples). */
class DerivedValuesTest {
    @Test fun heatIndex() {
        assertEquals(106.0, DerivedValues.heatIndexC(32.22, 70.0)!! * 9 / 5 + 32, 1.0)
        assertNull(DerivedValues.heatIndexC(25.0, 90.0))
        assertNull(DerivedValues.heatIndexC(null, 50.0))
    }

    @Test fun windChill() {
        assertEquals(6.0, DerivedValues.windChillC(-6.67, 15 / 2.236936)!! * 9 / 5 + 32, 1.0)
        assertNull(DerivedValues.windChillC(12.0, 10.0))
        assertNull(DerivedValues.windChillC(0.0, 1.0))
    }

    @Test fun degreeDays() {
        val (heating, cooling) = DerivedValues.degreeDays(5.0, 15.0)
        assertEquals(8.333, heating, 0.01)
        assertEquals(0.0, cooling, 0.0)
    }

    @Test fun radiationAndET0() {
        assertEquals(32.2, DerivedValues.extraterrestrialRadiation(-20.0, 246), 0.1)
        assertEquals(0.0, DerivedValues.extraterrestrialRadiation(80.0, 355), 0.0)
        assertEquals(5.0, DerivedValues.hargreavesET0(14.8, 26.6, 45.72, 196), 0.1)
    }
}
