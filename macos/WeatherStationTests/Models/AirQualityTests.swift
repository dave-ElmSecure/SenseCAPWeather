import XCTest
@testable import WeatherStation

final class AQIRiskTests: XCTestCase {
    func testGoodTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 0), .good)
        XCTAssertEqual(AQIRisk.tier(forAQI: 50), .good)
    }

    func testModerateTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 51), .moderate)
        XCTAssertEqual(AQIRisk.tier(forAQI: 100), .moderate)
    }

    func testUnhealthyForSensitiveGroupsTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 101), .unhealthySensitive)
    }

    func testUnhealthyTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 151), .unhealthy)
    }

    func testVeryUnhealthyTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 201), .veryUnhealthy)
    }

    func testHazardousBeyondAllTiers() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 301), .hazardous)
        XCTAssertEqual(AQIRisk.tier(forAQI: 500), .hazardous)
    }

    func testSeverityMapping() {
        XCTAssertEqual(AQIRisk.good.severity, .good)
        XCTAssertEqual(AQIRisk.moderate.severity, .warning)
        XCTAssertEqual(AQIRisk.unhealthySensitive.severity, .serious)
        XCTAssertEqual(AQIRisk.unhealthy.severity, .critical)
        XCTAssertEqual(AQIRisk.veryUnhealthy.severity, .critical)
        XCTAssertEqual(AQIRisk.hazardous.severity, .critical)
    }
}

final class AQIForecastTests: XCTestCase {
    func testNearestHourlyExactMatch() {
        let forecast = AQIForecast(hourly: [1_000: 5], daily: [:])
        let date = Date(timeIntervalSince1970: 1.0)
        XCTAssertEqual(forecast.nearestHourlyAQI(for: date), 5)
    }

    func testNearestHourlyWithinTolerance() {
        let forecast = AQIForecast(hourly: [1_000: 5, 10_000_000: 9], daily: [:])
        let date = Date(timeIntervalSince1970: 61.0) // 1000ms + 60s
        XCTAssertEqual(forecast.nearestHourlyAQI(for: date, toleranceSeconds: 30 * 60), 5)
    }

    func testNearestHourlyOutsideToleranceReturnsNil() {
        let forecast = AQIForecast(hourly: [1_000: 5], daily: [:])
        let date = Date(timeIntervalSince1970: 3600.0)
        XCTAssertNil(forecast.nearestHourlyAQI(for: date, toleranceSeconds: 0.1))
    }

    func testEmptyForecastIsEmpty() {
        XCTAssertTrue(AQIForecast.empty.hourly.isEmpty)
        XCTAssertTrue(AQIForecast.empty.daily.isEmpty)
    }

    func testDailyAQILookup() {
        let key = AQIForecast.dateKey(for: Date(timeIntervalSince1970: 0), timeZone: TimeZone(identifier: "UTC")!)
        let forecast = AQIForecast(hourly: [:], daily: [key: 42])
        XCTAssertEqual(forecast.dailyAQI(for: Date(timeIntervalSince1970: 0), timeZone: TimeZone(identifier: "UTC")!), 42)
    }

    func testDateKeyFormat() {
        let key = AQIForecast.dateKey(for: Date(timeIntervalSince1970: 0), timeZone: TimeZone(identifier: "UTC")!)
        XCTAssertEqual(key, "1970-01-01")
    }
}
