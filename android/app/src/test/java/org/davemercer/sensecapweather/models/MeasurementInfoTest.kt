package org.davemercer.sensecapweather.models

import org.davemercer.sensecapweather.R
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Port of ios/SenseCAP_WeatherTests/Models/MeasurementInfoTests.swift. */
class MeasurementInfoTest {
    @Test fun knownMeasurementReturnsItsInfo() {
        val info = MeasurementInfo.info("4097")
        assertEquals(R.string.measurement_temperature, info.labelRes)
        assertEquals("°C", info.unit)
    }

    @Test fun unknownMeasurementFallsBackToGenericLabel() {
        val info = MeasurementInfo.info("9999")
        assertEquals(R.string.measurement_unknown, info.labelRes)
        assertEquals("9999", info.labelArg)
        assertEquals("", info.unit)
    }

    @Test fun sortKeyOrdersPriorityMeasurementsFirst() =
        assertTrue(MeasurementInfo.sortComparator.compare("4097", "4098") < 0)

    @Test fun sortKeyPutsUnlistedMeasurementsLast() =
        assertTrue(MeasurementInfo.sortComparator.compare("4202", "4102") < 0)

    @Test fun unlistedMeasurementsSortById() =
        assertTrue(MeasurementInfo.sortComparator.compare("4102", "4103") < 0)

    @Test fun compassLabelNorth() = assertEquals("N", MeasurementInfo.compassLabel(0.0))
    @Test fun compassLabelEast() = assertEquals("E", MeasurementInfo.compassLabel(90.0))

    @Test fun compassLabelWrapsAbove360() {
        assertEquals("N", MeasurementInfo.compassLabel(360.0))
        assertEquals("N", MeasurementInfo.compassLabel(370.0))
    }

    @Test fun compassLabelHandlesNegativeDegrees() = assertEquals("W", MeasurementInfo.compassLabel(-90.0))

    @Test fun uvRiskLow() {
        assertEquals(UVRisk.LOW, MeasurementInfo.uvRisk(0.0))
        assertEquals(UVRisk.LOW, MeasurementInfo.uvRisk(2.9))
    }

    @Test fun uvRiskModerate() {
        assertEquals(UVRisk.MODERATE, MeasurementInfo.uvRisk(3.0))
        assertEquals(UVRisk.MODERATE, MeasurementInfo.uvRisk(5.9))
    }

    @Test fun uvRiskHigh() = assertEquals(UVRisk.HIGH, MeasurementInfo.uvRisk(6.0))
    @Test fun uvRiskVeryHigh() = assertEquals(UVRisk.VERY_HIGH, MeasurementInfo.uvRisk(8.0))

    @Test fun uvRiskExtremeBeyondEleven() {
        assertEquals(UVRisk.EXTREME, MeasurementInfo.uvRisk(11.0))
        assertEquals(UVRisk.EXTREME, MeasurementInfo.uvRisk(20.0))
    }

    @Test fun uvRiskSeverityMapping() {
        assertEquals(Severity.GOOD, UVRisk.LOW.severity)
        assertEquals(Severity.WARNING, UVRisk.MODERATE.severity)
        assertEquals(Severity.SERIOUS, UVRisk.HIGH.severity)
        assertEquals(Severity.CRITICAL, UVRisk.VERY_HIGH.severity)
        assertEquals(Severity.CRITICAL, UVRisk.EXTREME.severity)
    }
}
