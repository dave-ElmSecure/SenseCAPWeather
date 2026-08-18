import XCTest
@testable import WeatherStation

final class WeatherIconKeyTests: XCTestCase {
    func testThunderstormWinsOverEverything() {
        XCTAssertEqual(WeatherIconKey.forCondition("Thunderstorms likely", isDaytime: true), .storm)
    }

    func testSnow() {
        XCTAssertEqual(WeatherIconKey.forCondition("Snow showers", isDaytime: true), .snow)
    }

    func testRain() {
        XCTAssertEqual(WeatherIconKey.forCondition("Light rain", isDaytime: true), .rain)
    }

    func testFog() {
        XCTAssertEqual(WeatherIconKey.forCondition("Patchy fog", isDaytime: true), .fog)
    }

    func testCloudyDaytimeVsNighttime() {
        XCTAssertEqual(WeatherIconKey.forCondition("Cloudy", isDaytime: true), .cloud)
        XCTAssertEqual(WeatherIconKey.forCondition("Cloudy", isDaytime: false), .cloudMoon)
    }

    func testCloudyWordingWinsOverPartlyWording() {
        XCTAssertEqual(WeatherIconKey.forCondition("Partly Cloudy", isDaytime: true), .cloud)
    }

    func testPartlySunnyDaytimeVsNighttime() {
        XCTAssertEqual(WeatherIconKey.forCondition("Partly Sunny", isDaytime: true), .cloudSun)
        XCTAssertEqual(WeatherIconKey.forCondition("Mostly Clear", isDaytime: false), .cloudMoon)
    }

    func testClearDaytimeVsNighttime() {
        XCTAssertEqual(WeatherIconKey.forCondition("Sunny", isDaytime: true), .sun)
        XCTAssertEqual(WeatherIconKey.forCondition("Clear", isDaytime: false), .moon)
    }

    func testWMOCodeStorm() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(95, isDaytime: true), .storm)
        XCTAssertEqual(WeatherIconKey.forWMOCode(99, isDaytime: true), .storm)
    }

    func testWMOCodeSnow() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(71, isDaytime: true), .snow)
    }

    func testWMOCodeRain() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(61, isDaytime: true), .rain)
    }

    func testWMOCodeFog() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(45, isDaytime: true), .fog)
    }

    func testWMOCodeOvercast() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(3, isDaytime: true), .cloud)
        XCTAssertEqual(WeatherIconKey.forWMOCode(3, isDaytime: false), .cloudMoon)
    }

    func testWMOCodePartlyCloudy() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(2, isDaytime: true), .cloudSun)
        XCTAssertEqual(WeatherIconKey.forWMOCode(2, isDaytime: false), .cloudMoon)
    }

    func testWMOCodeClearOrUnrecognizedFallsBackToSunMoon() {
        XCTAssertEqual(WeatherIconKey.forWMOCode(0, isDaytime: true), .sun)
        XCTAssertEqual(WeatherIconKey.forWMOCode(0, isDaytime: false), .moon)
        XCTAssertEqual(WeatherIconKey.forWMOCode(12345, isDaytime: true), .sun)
    }
}
