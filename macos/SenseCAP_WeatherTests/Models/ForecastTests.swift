import XCTest
@testable import SenseCAP_Weather

/// Tests for WeatherIconKey (Models/Forecast.swift): its NWS
/// shortForecast-keyword matching (forCondition) and Open-Meteo WMO
/// weather-code matching (forWMOCode), including keyword-precedence and
/// day/night variants.
final class WeatherIconKeyTests: XCTestCase {
    /// "Thunderstorm(s)" text must map to .storm, taking priority over any other keyword present.
    func testThunderstormWinsOverEverything() {
        XCTAssertEqual(WeatherIconKey.forCondition("Thunderstorms likely", isDaytime: true), .storm)
    }

    /// "Snow" text must map to .snow.
    func testSnow() {
        XCTAssertEqual(WeatherIconKey.forCondition("Snow showers", isDaytime: true), .snow)
    }

    /// "Rain" text must map to .rain.
    func testRain() {
        XCTAssertEqual(WeatherIconKey.forCondition("Light rain", isDaytime: true), .rain)
    }

    /// "Fog" text must map to .fog.
    func testFog() {
        XCTAssertEqual(WeatherIconKey.forCondition("Patchy fog", isDaytime: true), .fog)
    }

    /// "Cloudy" text must map to .cloud by day and .cloudMoon by night.
    func testCloudyDaytimeVsNighttime() {
        XCTAssertEqual(WeatherIconKey.forCondition("Cloudy", isDaytime: true), .cloud)
        XCTAssertEqual(WeatherIconKey.forCondition("Cloudy", isDaytime: false), .cloudMoon)
    }

    /// "Partly Cloudy" must resolve to .cloud since the cloudy/overcast check runs before the partly/mostly check.
    func testCloudyWordingWinsOverPartlyWording() {
        XCTAssertEqual(WeatherIconKey.forCondition("Partly Cloudy", isDaytime: true), .cloud)
    }

    /// "Partly"/"Mostly" wording must map to .cloudSun by day and .cloudMoon by night.
    func testPartlySunnyDaytimeVsNighttime() {
        XCTAssertEqual(WeatherIconKey.forCondition("Partly Sunny", isDaytime: true), .cloudSun)
        XCTAssertEqual(WeatherIconKey.forCondition("Mostly Clear", isDaytime: false), .cloudMoon)
    }

    /// Plain clear-sky text must map to .sun by day and .moon by night.
    func testClearDaytimeVsNighttime() {
        XCTAssertEqual(WeatherIconKey.forCondition("Sunny", isDaytime: true), .sun)
        XCTAssertEqual(WeatherIconKey.forCondition("Clear", isDaytime: false), .moon)
    }

    /// WMO codes 95/99 (thunderstorm) must map to .storm.
    func testWMOCodeStorm() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(95, isDaytime: true), .storm)
        XCTAssertEqual(WeatherIconKey.forWMOCode(99, isDaytime: true), .storm)
    }

    /// WMO code 71 (slight snow) must map to .snow.
    func testWMOCodeSnow() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(71, isDaytime: true), .snow)
    }

    /// WMO code 61 (slight rain) must map to .rain.
    func testWMOCodeRain() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(61, isDaytime: true), .rain)
    }

    /// WMO code 45 (fog) must map to .fog.
    func testWMOCodeFog() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(45, isDaytime: true), .fog)
    }

    /// WMO code 3 (overcast) must map to .cloud by day and .cloudMoon by night.
    func testWMOCodeOvercast() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(3, isDaytime: true), .cloud)
        XCTAssertEqual(WeatherIconKey.forWMOCode(3, isDaytime: false), .cloudMoon)
    }

    /// WMO code 2 (partly cloudy) must map to .cloudSun by day and .cloudMoon by night.
    func testWMOCodePartlyCloudy() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(2, isDaytime: true), .cloudSun)
        XCTAssertEqual(WeatherIconKey.forWMOCode(2, isDaytime: false), .cloudMoon)
    }

    /// WMO code 0 (clear) and any unrecognized code must fall back to .sun/.moon by day/night.
    func testWMOCodeClearOrUnrecognizedFallsBackToSunMoon() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(0, isDaytime: true), .sun)
        XCTAssertEqual(WeatherIconKey.forWMOCode(0, isDaytime: false), .moon)
        XCTAssertEqual(WeatherIconKey.forWMOCode(12345, isDaytime: true), .sun)
    }
}

/// Tests for ForecastUnitConversion (Models/Forecast.swift):
/// convertTemperature()'s °F/°C normalization and convertWindText()'s
/// regex-based mph text parsing/rebuilding.
final class ForecastUnitConversionTests: XCTestCase {
    /// Converting an NWS Fahrenheit reading to the Fahrenheit TemperatureUnit must round-trip to the same whole number.
    func testTemperatureFahrenheitTargetMatchesNWSValue() {
        XCTAssertEqual(ForecastUnitConversion.convertTemperature(68, from: "F", to: .fahrenheit), 68)
    }

    /// Converting an NWS Fahrenheit reading to the Celsius TemperatureUnit must use the standard formula, rounded to a whole degree.
    func testTemperatureCelsiusTargetConverts() {
        XCTAssertEqual(ForecastUnitConversion.convertTemperature(68, from: "F", to: .celsius), 20)
    }

    /// A nil temperature must return nil rather than crashing.
    func testTemperatureNilValueReturnsNil() {
        XCTAssertNil(ForecastUnitConversion.convertTemperature(nil, from: "F", to: .celsius))
    }

    /// Choosing mph must return the source text verbatim, avoiding a lossy mph->m/s->mph round-trip.
    func testWindTextMphTargetLeavesTextUnchanged() {
        XCTAssertEqual(ForecastUnitConversion.convertWindText("5 to 10 mph", to: .mph), "5 to 10 mph")
    }

    /// A single "X mph" value must convert to the target unit's number and suffix.
    func testWindTextSingleValueConverts() {
        XCTAssertEqual(ForecastUnitConversion.convertWindText("10 mph", to: .knots), "9 kn")
    }

    /// A "X to Y mph" range must have both numbers converted, keeping the "to"/unit shape.
    func testWindTextRangeValueConvertsBothNumbers() {
        XCTAssertEqual(ForecastUnitConversion.convertWindText("5 to 10 mph", to: .kph), "8 to 16 km/h")
    }

    /// A nil wind-text string must return nil rather than crashing.
    func testWindTextNilValueReturnsNil() {
        XCTAssertNil(ForecastUnitConversion.convertWindText(nil, to: .knots))
    }
}
