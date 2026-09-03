import XCTest
@testable import SenseCAP_Weather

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

    /// 101325 Pa (1 standard atmosphere) must convert to the textbook 760.0 mmHg.
    func testPascalsToMmHg() {
        XCTAssertEqual(UnitConversion.pascalsToMmHg(101325), 760.0, accuracy: 0.1)
    }

    /// 101325 Pa (1 standard atmosphere) must convert to the textbook 1013.25 hPa (rounded to 1013.3).
    func testPascalsToHPa() {
        XCTAssertEqual(UnitConversion.pascalsToHPa(101325), 1013.3, accuracy: 0.1)
    }

    /// 1 m/s must convert to 1.9 knots (rounded to 1 decimal place).
    func testMpsToKnots() {
        XCTAssertEqual(UnitConversion.mpsToKnots(1), 1.9)
    }

    /// 1 m/s must convert to 2.2 mph (rounded to 1 decimal place).
    func testMpsToMph() {
        XCTAssertEqual(UnitConversion.mpsToMph(1), 2.2)
    }

    /// 1 m/s must convert to the exact 3.6 km/h.
    func testMpsToKph() {
        XCTAssertEqual(UnitConversion.mpsToKph(1), 3.6)
    }

    /// 1 m/s must convert to 710777 smoots/fortnight (1 smoot = 1.7018 m, 1 fortnight = 1,209,600 s), rounded to the nearest whole smoot.
    func testMpsToSmootsPerFortnight() {
        XCTAssertEqual(UnitConversion.mpsToSmootsPerFortnight(1), 710777)
    }

    /// A tiny fractional input must round cleanly to 1 decimal place rather than retaining excess precision.
    func testRoundsToOneDecimalPlace() {
        XCTAssertEqual(UnitConversion.celsiusToFahrenheit(0.001), 32.0)
    }
}

/// Tests for TemperatureUnit/PressureUnit/SpeedUnit (Formatting/UnitPreferences.swift):
/// each case's convert() math and symbol.
final class UnitPreferenceTests: XCTestCase {
    /// TemperatureUnit.celsius must pass the raw Celsius value through unchanged.
    func testTemperatureCelsiusIsPassthrough() {
        XCTAssertEqual(TemperatureUnit.celsius.convert(celsius: 21), 21)
        XCTAssertEqual(TemperatureUnit.celsius.symbol, "°C")
    }

    /// TemperatureUnit.fahrenheit must convert like UnitConversion.celsiusToFahrenheit.
    func testTemperatureFahrenheitConverts() {
        XCTAssertEqual(TemperatureUnit.fahrenheit.convert(celsius: 0), 32.0)
        XCTAssertEqual(TemperatureUnit.fahrenheit.symbol, "°F")
    }

    /// Every PressureUnit case must convert from pascals and report the matching symbol.
    func testPressureUnitsConvert() {
        XCTAssertEqual(PressureUnit.inHg.convert(pascals: 101325), 29.92, accuracy: 0.01)
        XCTAssertEqual(PressureUnit.mmHg.convert(pascals: 101325), 760.0, accuracy: 0.1)
        XCTAssertEqual(PressureUnit.hPa.convert(pascals: 101325), 1013.3, accuracy: 0.1)
        XCTAssertEqual(PressureUnit.inHg.symbol, "inHg")
        XCTAssertEqual(PressureUnit.mmHg.symbol, "mmHg")
        XCTAssertEqual(PressureUnit.hPa.symbol, "hPa")
    }

    /// SpeedUnit.metersPerSecond must pass the raw m/s value through unchanged; every other case must convert.
    func testSpeedUnitsConvert() {
        XCTAssertEqual(SpeedUnit.metersPerSecond.convert(metersPerSecond: 1), 1)
        XCTAssertEqual(SpeedUnit.knots.convert(metersPerSecond: 1), 1.9)
        XCTAssertEqual(SpeedUnit.mph.convert(metersPerSecond: 1), 2.2)
        XCTAssertEqual(SpeedUnit.kph.convert(metersPerSecond: 1), 3.6)
        XCTAssertEqual(SpeedUnit.smootsPerFortnight.convert(metersPerSecond: 1), 710777)
        XCTAssertEqual(SpeedUnit.smootsPerFortnight.symbol, "s/f")
    }

    /// allCasesSortedByLabel must list every case in ascending alphabetical order by `label`, regardless of declaration order.
    func testAllCasesSortedByLabel() {
        XCTAssertEqual(TemperatureUnit.allCasesSortedByLabel, [.celsius, .fahrenheit])
        XCTAssertEqual(PressureUnit.allCasesSortedByLabel, [.hPa, .inHg, .mmHg])
        XCTAssertEqual(SpeedUnit.allCasesSortedByLabel, [.kph, .knots, .metersPerSecond, .mph, .smootsPerFortnight])
    }
}

/// Tests for ReadingFormatter (Formatting/UnitConversion.swift):
/// displayString()'s per-measurement formatting, chartValue()'s
/// converted-value-plus-unit output, and formatValue()'s agreement with
/// the web dashboard's own Python "%g" formatting.
/// All parameterized by the caller's UnitPreferences (Settings menu).
final class ReadingFormatterTests: XCTestCase {
    /// Air Temperature must render in whichever TemperatureUnit is selected.
    func testTemperatureRendersSelectedUnit() {
        let fahrenheit = ReadingFormatter.displayString(measurementID: "4097", value: 0, unit: "°C", preferences: .default)
        XCTAssertEqual(fahrenheit, "32 °F")
        let celsius = ReadingFormatter.displayString(
            measurementID: "4097", value: 0, unit: "°C",
            preferences: UnitPreferences(temperature: .celsius, pressure: .inHg, speed: .knots)
        )
        XCTAssertEqual(celsius, "0 °C")
    }

    /// Barometric Pressure must render in whichever PressureUnit is selected.
    func testPressureRendersSelectedUnit() {
        let inHg = ReadingFormatter.displayString(measurementID: "4101", value: 101325, unit: "Pa", preferences: .default)
        XCTAssertEqual(inHg, "29.92 inHg")
        let hPa = ReadingFormatter.displayString(
            measurementID: "4101", value: 101325, unit: "Pa",
            preferences: UnitPreferences(temperature: .fahrenheit, pressure: .hPa, speed: .knots)
        )
        XCTAssertEqual(hPa, "1013.3 hPa")
    }

    /// Both rain measurements must always render with exactly one decimal
    /// place, however many significant digits the raw figure carries.
    func testRainRendersOneDecimalPlace() {
        // A rolling 24h total is a sum of 0.254 mm tipping-bucket
        // increments, which %g would render as "3.048".
        XCTAssertEqual(
            ReadingFormatter.displayString(measurementID: "4213", value: 3.048, unit: "mm", preferences: .default),
            "3.0 mm"
        )
        XCTAssertEqual(
            ReadingFormatter.displayString(measurementID: "4113", value: 0.762, unit: "mm/hour", preferences: .default),
            "0.8 mm/hour"
        )
    }

    /// A whole-number rain figure must keep its decimal place rather than
    /// rendering bare, so the tile doesn't shed a digit as it crosses a
    /// whole number.
    func testWholeNumberRainKeepsItsDecimalPlace() {
        XCTAssertEqual(
            ReadingFormatter.displayString(measurementID: "4213", value: 0, unit: "mm", preferences: .default),
            "0.0 mm"
        )
        XCTAssertEqual(
            ReadingFormatter.displayString(measurementID: "4213", value: 12, unit: "mm", preferences: .default),
            "12.0 mm"
        )
    }

    /// Wind Speed must render in whichever SpeedUnit is selected.
    func testWindSpeedRendersSelectedUnit() {
        let knots = ReadingFormatter.displayString(measurementID: "4105", value: 1, unit: "m/s", preferences: .default)
        XCTAssertEqual(knots, "1.9 kn")
        let kph = ReadingFormatter.displayString(
            measurementID: "4105", value: 1, unit: "m/s",
            preferences: UnitPreferences(temperature: .fahrenheit, pressure: .inHg, speed: .kph)
        )
        XCTAssertEqual(kph, "3.6 km/h")
    }

    /// Peak Wind Gust must render converted the same way as Wind Speed.
    func testPeakWindGustRendersSelectedUnit() {
        let display = ReadingFormatter.displayString(measurementID: "4191", value: 1, unit: "m/s", preferences: .default)
        XCTAssertEqual(display, "1.9 kn")
    }

    /// A measurement with no registered formatter must fall back to "<value> <unit>".
    func testGenericMeasurementUsesRawValueAndUnit() {
        let display = ReadingFormatter.displayString(measurementID: "4098", value: 55, unit: "%", preferences: .default)
        XCTAssertEqual(display, "55 %")
    }

    /// The generic fallback must not leave a trailing space when the unit is empty.
    func testEmptyUnitOmitsTrailingSpace() {
        let display = ReadingFormatter.displayString(measurementID: "4190", value: 3, unit: "", preferences: .default)
        XCTAssertEqual(display, "3")
    }

    /// chartValue() for Air Temperature must return the selected unit's converted value and symbol.
    func testChartValueForTemperature() {
        let (value, unit) = ReadingFormatter.chartValue(measurementID: "4097", rawValue: 0, fallbackUnit: "°C", preferences: .default)
        XCTAssertEqual(value, 32.0)
        XCTAssertEqual(unit, "°F")
    }

    /// chartValue() for a measurement with no registered converter must pass the raw value/unit through unchanged.
    func testChartValueForUnknownMeasurementPassesThrough() {
        let (value, unit) = ReadingFormatter.chartValue(measurementID: "4098", rawValue: 55, fallbackUnit: "%", preferences: .default)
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

    /// formatValue() must agree with Python's f"{value:g}" — the web
    /// dashboard's formatter (_weather_readings.py's format_value) — so one
    /// reading renders identically in both places. Every expectation below is
    /// the literal output of the corresponding Python f-string; the first two
    /// are cases an earlier "2 decimal places" implementation got wrong in
    /// opposite directions.
    func testFormatValueMatchesPythonGeneralFormat() {
        XCTAssertEqual(ReadingFormatter.formatValue(0.254), "0.254")
        XCTAssertEqual(ReadingFormatter.formatValue(12345.678), "12345.7")
        XCTAssertEqual(ReadingFormatter.formatValue(0.123456789), "0.123457")
        XCTAssertEqual(ReadingFormatter.formatValue(1013.25), "1013.25")
        XCTAssertEqual(ReadingFormatter.formatValue(120000.0), "120000")
        XCTAssertEqual(ReadingFormatter.formatValue(0.0), "0")
    }

    /// formatValue() must switch to exponential notation at the same
    /// thresholds %g does (exponent < -4, or >= 6), including the carry case
    /// where rounding to 6 significant digits pushes a value up into the next
    /// exponent.
    func testFormatValueUsesExponentialNotationAtTheSameThresholdsAsPython() {
        XCTAssertEqual(ReadingFormatter.formatValue(1_000_000.0), "1e+06")
        XCTAssertEqual(ReadingFormatter.formatValue(1_234_567.0), "1.23457e+06")
        XCTAssertEqual(ReadingFormatter.formatValue(999_999.4), "999999")
        XCTAssertEqual(ReadingFormatter.formatValue(999_999.6), "1e+06")
        XCTAssertEqual(ReadingFormatter.formatValue(0.0001), "0.0001")
        XCTAssertEqual(ReadingFormatter.formatValue(0.00001), "1e-05")
    }
}
