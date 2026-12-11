package org.davemercer.sensecapweather.formatting

import org.junit.Assert.assertEquals
import org.junit.Test

/** Port of ios/SenseCAP_WeatherTests/Formatting/UnitConversionTests.swift (UnitConversionTests). */
class UnitConversionTest {
    @Test fun celsiusToFahrenheit() {
        assertEquals(32.0, UnitConversion.celsiusToFahrenheit(0.0), 0.0)
        assertEquals(212.0, UnitConversion.celsiusToFahrenheit(100.0), 0.0)
    }

    @Test fun pascalsToInHg() = assertEquals(29.92, UnitConversion.pascalsToInHg(101325.0), 0.01)
    @Test fun pascalsToMmHg() = assertEquals(760.0, UnitConversion.pascalsToMmHg(101325.0), 0.1)
    @Test fun pascalsToHPa() = assertEquals(1013.3, UnitConversion.pascalsToHPa(101325.0), 0.1)
    @Test fun mpsToKnots() = assertEquals(1.9, UnitConversion.mpsToKnots(1.0), 0.0)
    @Test fun mpsToMph() = assertEquals(2.2, UnitConversion.mpsToMph(1.0), 0.0)
    @Test fun mpsToKph() = assertEquals(3.6, UnitConversion.mpsToKph(1.0), 0.0)
    @Test fun mpsToSmootsPerFortnight() = assertEquals(710777.0, UnitConversion.mpsToSmootsPerFortnight(1.0), 0.0)
    @Test fun roundsToOneDecimalPlace() = assertEquals(32.0, UnitConversion.celsiusToFahrenheit(0.001), 0.0)

    /** Swift's `.rounded()` rounds half away from zero; Kotlin's `round` is half-even. */
    @Test fun roundsHalfAwayFromZeroLikeSwift() {
        assertEquals(-3.0, roundHalfAwayFromZero(-2.5), 0.0)
        assertEquals(3.0, roundHalfAwayFromZero(2.5), 0.0)
        assertEquals(1.0, roundHalfAwayFromZero(0.5), 0.0)
        assertEquals(-2.0, roundHalfAwayFromZero(-2.4), 0.0)
    }
}

/** Port of UnitPreferenceTests. */
class UnitPreferenceTest {
    @Test fun temperatureCelsiusIsPassthrough() {
        assertEquals(21.0, TemperatureUnit.CELSIUS.convert(21.0), 0.0)
        assertEquals("°C", TemperatureUnit.CELSIUS.symbol)
    }

    @Test fun temperatureFahrenheitConverts() {
        assertEquals(32.0, TemperatureUnit.FAHRENHEIT.convert(0.0), 0.0)
        assertEquals("°F", TemperatureUnit.FAHRENHEIT.symbol)
    }

    @Test fun pressureUnitsConvert() {
        assertEquals(29.92, PressureUnit.IN_HG.convert(101325.0), 0.01)
        assertEquals(760.0, PressureUnit.MM_HG.convert(101325.0), 0.1)
        assertEquals(1013.3, PressureUnit.HPA.convert(101325.0), 0.1)
        assertEquals("inHg", PressureUnit.IN_HG.symbol)
        assertEquals("mmHg", PressureUnit.MM_HG.symbol)
        assertEquals("hPa", PressureUnit.HPA.symbol)
    }

    @Test fun speedUnitsConvert() {
        assertEquals(1.0, SpeedUnit.METERS_PER_SECOND.convert(1.0), 0.0)
        assertEquals(1.9, SpeedUnit.KNOTS.convert(1.0), 0.0)
        assertEquals(2.2, SpeedUnit.MPH.convert(1.0), 0.0)
        assertEquals(3.6, SpeedUnit.KPH.convert(1.0), 0.0)
        assertEquals(710777.0, SpeedUnit.SMOOTS_PER_FORTNIGHT.convert(1.0), 0.0)
        assertEquals("s/f", SpeedUnit.SMOOTS_PER_FORTNIGHT.symbol)
    }

    @Test fun storageValuesMatchIOSRawValues() {
        assertEquals(listOf("celsius", "fahrenheit"), TemperatureUnit.entries.map { it.storageValue })
        assertEquals(listOf("inHg", "mmHg", "hPa"), PressureUnit.entries.map { it.storageValue })
        assertEquals(listOf("metersPerSecond", "knots", "mph", "kph", "smootsPerFortnight"), SpeedUnit.entries.map { it.storageValue })
        assertEquals(SpeedUnit.KNOTS, SpeedUnit.fromStorage("bogus"))
    }

    @Test fun sortedByLabel() {
        val english = mapOf(
            TemperatureUnit.CELSIUS to "Celsius (°C)", TemperatureUnit.FAHRENHEIT to "Fahrenheit (°F)",
            PressureUnit.IN_HG to "Inches of Mercury (inHg)", PressureUnit.MM_HG to "Millimeters of Mercury (mmHg)",
            PressureUnit.HPA to "Hectopascals (hPa)",
            SpeedUnit.METERS_PER_SECOND to "Meters/Second (m/s)", SpeedUnit.KNOTS to "Knots (kn)",
            SpeedUnit.MPH to "Miles/Hour (mph)", SpeedUnit.KPH to "Kilometers/Hour (km/h)",
            SpeedUnit.SMOOTS_PER_FORTNIGHT to "Smoots/Fortnight (s/f)",
        )
        val label: (Any) -> String = { english.getValue(it as Enum<*>) }
        assertEquals(listOf(TemperatureUnit.CELSIUS, TemperatureUnit.FAHRENHEIT), sortedByLabel(TemperatureUnit.entries, label))
        assertEquals(listOf(PressureUnit.HPA, PressureUnit.IN_HG, PressureUnit.MM_HG), sortedByLabel(PressureUnit.entries, label))
        assertEquals(
            listOf(SpeedUnit.KPH, SpeedUnit.KNOTS, SpeedUnit.METERS_PER_SECOND, SpeedUnit.MPH, SpeedUnit.SMOOTS_PER_FORTNIGHT),
            sortedByLabel(SpeedUnit.entries, label),
        )
    }
}

/** Port of ReadingFormatterTests. */
class ReadingFormatterTest {
    private val default = UnitPreferences.DEFAULT

    @Test fun temperatureRendersSelectedUnit() {
        assertEquals("32 °F", ReadingFormatter.displayString("4097", 0.0, "°C", default))
        assertEquals("0 °C", ReadingFormatter.displayString("4097", 0.0, "°C", UnitPreferences(TemperatureUnit.CELSIUS, PressureUnit.IN_HG, SpeedUnit.KNOTS)))
    }

    @Test fun pressureRendersSelectedUnit() {
        assertEquals("29.92 inHg", ReadingFormatter.displayString("4101", 101325.0, "Pa", default))
        assertEquals("1013.3 hPa", ReadingFormatter.displayString("4101", 101325.0, "Pa", UnitPreferences(TemperatureUnit.FAHRENHEIT, PressureUnit.HPA, SpeedUnit.KNOTS)))
    }

    @Test fun rainRendersOneDecimalPlace() {
        assertEquals("3.0 mm", ReadingFormatter.displayString("4213", 3.048, "mm", default))
        assertEquals("0.8 mm/hour", ReadingFormatter.displayString("4113", 0.762, "mm/hour", default))
    }

    @Test fun wholeNumberRainKeepsItsDecimalPlace() {
        assertEquals("0.0 mm", ReadingFormatter.displayString("4213", 0.0, "mm", default))
        assertEquals("12.0 mm", ReadingFormatter.displayString("4213", 12.0, "mm", default))
    }

    @Test fun windSpeedRendersSelectedUnit() {
        assertEquals("1.9 kn", ReadingFormatter.displayString("4105", 1.0, "m/s", default))
        assertEquals("3.6 km/h", ReadingFormatter.displayString("4105", 1.0, "m/s", UnitPreferences(TemperatureUnit.FAHRENHEIT, PressureUnit.IN_HG, SpeedUnit.KPH)))
    }

    @Test fun peakWindGustRendersSelectedUnit() = assertEquals("1.9 kn", ReadingFormatter.displayString("4191", 1.0, "m/s", default))
    @Test fun genericMeasurementUsesRawValueAndUnit() = assertEquals("55 %", ReadingFormatter.displayString("4098", 55.0, "%", default))
    @Test fun emptyUnitOmitsTrailingSpace() = assertEquals("3", ReadingFormatter.displayString("4190", 3.0, "", default))

    @Test fun chartValueForTemperature() {
        val (value, unit) = ReadingFormatter.chartValue("4097", 0.0, "°C", default)
        assertEquals(32.0, value, 0.0)
        assertEquals("°F", unit)
    }

    @Test fun chartValueForUnknownMeasurementPassesThrough() {
        val (value, unit) = ReadingFormatter.chartValue("4098", 55.0, "%", default)
        assertEquals(55.0, value, 0.0)
        assertEquals("%", unit)
    }

    @Test fun formatValueDropsTrailingZeros() {
        assertEquals("1.5", ReadingFormatter.formatValue(1.50))
        assertEquals("1", ReadingFormatter.formatValue(1.0))
    }

    @Test fun formatValueKeepsSignificantDecimals() = assertEquals("1.23", ReadingFormatter.formatValue(1.23))
    @Test fun formatValueHandlesNegativeNumbers() = assertEquals("-5", ReadingFormatter.formatValue(-5.0))

    @Test fun formatValueMatchesPythonGeneralFormat() {
        assertEquals("0.254", ReadingFormatter.formatValue(0.254))
        assertEquals("12345.7", ReadingFormatter.formatValue(12345.678))
        assertEquals("0.123457", ReadingFormatter.formatValue(0.123456789))
        assertEquals("1013.25", ReadingFormatter.formatValue(1013.25))
        assertEquals("120000", ReadingFormatter.formatValue(120000.0))
        assertEquals("0", ReadingFormatter.formatValue(0.0))
    }

    @Test fun formatValueUsesExponentialNotationAtTheSameThresholdsAsPython() {
        assertEquals("1e+06", ReadingFormatter.formatValue(1_000_000.0))
        assertEquals("1.23457e+06", ReadingFormatter.formatValue(1_234_567.0))
        assertEquals("999999", ReadingFormatter.formatValue(999_999.4))
        assertEquals("1e+06", ReadingFormatter.formatValue(999_999.6))
        assertEquals("0.0001", ReadingFormatter.formatValue(0.0001))
        assertEquals("1e-05", ReadingFormatter.formatValue(0.00001))
    }
}
