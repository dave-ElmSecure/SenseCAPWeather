import XCTest
@testable import WeatherStation

final class UnitConversionTests: XCTestCase {
    func testCelsiusToFahrenheit() {
        XCTAssertEqual(UnitConversion.celsiusToFahrenheit(0), 32.0)
        XCTAssertEqual(UnitConversion.celsiusToFahrenheit(100), 212.0)
    }

    func testPascalsToMmHg() {
        XCTAssertEqual(UnitConversion.pascalsToMmHg(133322), 1000.0, accuracy: 0.1)
    }

    func testMpsToKnots() {
        XCTAssertEqual(UnitConversion.mpsToKnots(1), 1.9)
    }

    func testRoundsToOneDecimalPlace() {
        XCTAssertEqual(UnitConversion.celsiusToFahrenheit(0.001), 32.0)
    }
}

final class ReadingFormatterTests: XCTestCase {
    func testTemperatureShowsBothUnits() {
        let display = ReadingFormatter.displayString(measurementID: "4097", value: 0, unit: "°C")
        XCTAssertEqual(display, "0 °C / 32 °F")
    }

    func testPressureConvertsToMmHg() {
        let display = ReadingFormatter.displayString(measurementID: "4101", value: 133322, unit: "Pa")
        XCTAssertEqual(display, "1000 mmHg")
    }

    func testWindSpeedConvertsToKnots() {
        let display = ReadingFormatter.displayString(measurementID: "4105", value: 1, unit: "m/s")
        XCTAssertEqual(display, "1.9 kn")
    }

    func testPeakWindGustConvertsToKnots() {
        let display = ReadingFormatter.displayString(measurementID: "4191", value: 1, unit: "m/s")
        XCTAssertEqual(display, "1.9 kn")
    }

    func testGenericMeasurementUsesRawValueAndUnit() {
        let display = ReadingFormatter.displayString(measurementID: "4098", value: 55, unit: "%")
        XCTAssertEqual(display, "55 %")
    }

    func testEmptyUnitOmitsTrailingSpace() {
        let display = ReadingFormatter.displayString(measurementID: "4190", value: 3, unit: "")
        XCTAssertEqual(display, "3")
    }

    func testChartValueForTemperature() {
        let (value, unit) = ReadingFormatter.chartValue(measurementID: "4097", rawValue: 0, fallbackUnit: "°C")
        XCTAssertEqual(value, 32.0)
        XCTAssertEqual(unit, "°F")
    }

    func testChartValueForUnknownMeasurementPassesThrough() {
        let (value, unit) = ReadingFormatter.chartValue(measurementID: "4098", rawValue: 55, fallbackUnit: "%")
        XCTAssertEqual(value, 55)
        XCTAssertEqual(unit, "%")
    }

    func testFormatValueDropsTrailingZeros() {
        XCTAssertEqual(ReadingFormatter.formatValue(1.50), "1.5")
        XCTAssertEqual(ReadingFormatter.formatValue(1.0), "1")
    }

    func testFormatValueKeepsSignificantDecimals() {
        XCTAssertEqual(ReadingFormatter.formatValue(1.23), "1.23")
    }

    func testFormatValueHandlesNegativeNumbers() {
        XCTAssertEqual(ReadingFormatter.formatValue(-5.0), "-5")
    }
}
