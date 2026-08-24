import XCTest
@testable import WeatherStation

/// Tests for UnitConversion (Formatting/UnitConversion.swift): the raw
/// Celsius/pascal/m-per-s converters and their rounding (1 decimal place,
/// except pascals-to-inHg which rounds to 2).
final class UnitConversionTests: XCTestCase {
    /// Celsius values must convert to Fahrenheit using the standard formula.
    func testCelsiusToFahrenheit() {
        XCTAssertEqual(UnitConversion.celsiusToFahrenheit(0), 32.0)
        XCTAssertEqual(UnitConversion.celsiusToFahrenheit(100), 212.0)
    }

    /// 101325 Pa (1 standard atmosphere) must convert to the textbook 29.92 inHg.
    func testPascalsToInHg() {
        XCTAssertEqual(UnitConversion.pascalsToInHg(101325), 29.92, accuracy: 0.01)
    }

    /// 1 m/s must convert to 1.9 knots (rounded to 1 decimal place).
    func testMpsToKnots() {
        XCTAssertEqual(UnitConversion.mpsToKnots(1), 1.9)
    }

    /// A tiny fractional input must round cleanly to 1 decimal place rather than retaining excess precision.
    func testRoundsToOneDecimalPlace() {
        XCTAssertEqual(UnitConversion.celsiusToFahrenheit(0.001), 32.0)
    }
}

/// Tests for ReadingFormatter (Formatting/UnitConversion.swift):
/// displayString()'s per-measurement formatting, chartValue()'s
/// converted-value-plus-unit output, and formatValue()'s decimal trimming.
final class ReadingFormatterTests: XCTestCase {
    /// Air Temperature must render as the combined "X °C / Y °F" string.
    func testTemperatureShowsBothUnits() {
        let display = ReadingFormatter.displayString(measurementID: "4097", value: 0, unit: "°C")
        XCTAssertEqual(display, "0 °C / 32 °F")
    }

    /// Barometric Pressure must render converted to inHg.
    func testPressureConvertsToInHg() {
        let display = ReadingFormatter.displayString(measurementID: "4101", value: 101325, unit: "Pa")
        XCTAssertEqual(display, "29.92 inHg")
    }

    /// Wind Speed must render converted to knots.
    func testWindSpeedConvertsToKnots() {
        let display = ReadingFormatter.displayString(measurementID: "4105", value: 1, unit: "m/s")
        XCTAssertEqual(display, "1.9 kn")
    }

    /// Peak Wind Gust must render converted to knots.
    func testPeakWindGustConvertsToKnots() {
        let display = ReadingFormatter.displayString(measurementID: "4191", value: 1, unit: "m/s")
        XCTAssertEqual(display, "1.9 kn")
    }

    /// A measurement with no registered formatter must fall back to "<value> <unit>".
    func testGenericMeasurementUsesRawValueAndUnit() {
        let display = ReadingFormatter.displayString(measurementID: "4098", value: 55, unit: "%")
        XCTAssertEqual(display, "55 %")
    }

    /// The generic fallback must not leave a trailing space when the unit is empty.
    func testEmptyUnitOmitsTrailingSpace() {
        let display = ReadingFormatter.displayString(measurementID: "4190", value: 3, unit: "")
        XCTAssertEqual(display, "3")
    }

    /// chartValue() for Air Temperature must return the Fahrenheit-converted value and "°F" unit.
    func testChartValueForTemperature() {
        let (value, unit) = ReadingFormatter.chartValue(measurementID: "4097", rawValue: 0, fallbackUnit: "°C")
        XCTAssertEqual(value, 32.0)
        XCTAssertEqual(unit, "°F")
    }

    /// chartValue() for a measurement with no registered converter must pass the raw value/unit through unchanged.
    func testChartValueForUnknownMeasurementPassesThrough() {
        let (value, unit) = ReadingFormatter.chartValue(measurementID: "4098", rawValue: 55, fallbackUnit: "%")
        XCTAssertEqual(value, 55)
        XCTAssertEqual(unit, "%")
    }

    /// formatValue() must drop trailing zeros (1.50 -> "1.5", 1.0 -> "1").
    func testFormatValueDropsTrailingZeros() {
        XCTAssertEqual(ReadingFormatter.formatValue(1.50), "1.5")
        XCTAssertEqual(ReadingFormatter.formatValue(1.0), "1")
    }

    /// formatValue() must keep meaningful decimal digits (1.23 stays "1.23").
    func testFormatValueKeepsSignificantDecimals() {
        XCTAssertEqual(ReadingFormatter.formatValue(1.23), "1.23")
    }

    /// formatValue() must handle negative whole numbers correctly (-5.0 -> "-5").
    func testFormatValueHandlesNegativeNumbers() {
        XCTAssertEqual(ReadingFormatter.formatValue(-5.0), "-5")
    }
}
