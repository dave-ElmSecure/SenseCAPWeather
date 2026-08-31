import XCTest
@testable import SenseCAP_Weather

/// Tests for AQIRisk (Models/AirQuality.swift): EPA tier boundary
/// classification and severity mapping.
final class AQIRiskTests: XCTestCase {
    /// AQI 0-50 must classify as .good.
    func testGoodTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 0), .good)
        XCTAssertEqual(AQIRisk.tier(forAQI: 50), .good)
    }

    /// AQI 51-100 must classify as .moderate.
    func testModerateTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 51), .moderate)
        XCTAssertEqual(AQIRisk.tier(forAQI: 100), .moderate)
    }

    /// AQI 101-150 must classify as .unhealthySensitive.
    func testUnhealthyForSensitiveGroupsTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 101), .unhealthySensitive)
    }

    /// AQI 151-200 must classify as .unhealthy.
    func testUnhealthyTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 151), .unhealthy)
    }

    /// AQI 201-300 must classify as .veryUnhealthy.
    func testVeryUnhealthyTier() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 201), .veryUnhealthy)
    }

    /// AQI above 300 must classify as .hazardous.
    func testHazardousBeyondAllTiers() {
        XCTAssertEqual(AQIRisk.tier(forAQI: 301), .hazardous)
        XCTAssertEqual(AQIRisk.tier(forAQI: 500), .hazardous)
    }

    /// Each AQIRisk case must map to its documented Severity badge tier.
    func testSeverityMapping() {
        XCTAssertEqual(AQIRisk.good.severity, .good)
        XCTAssertEqual(AQIRisk.moderate.severity, .warning)
        XCTAssertEqual(AQIRisk.unhealthySensitive.severity, .serious)
        XCTAssertEqual(AQIRisk.unhealthy.severity, .critical)
        XCTAssertEqual(AQIRisk.veryUnhealthy.severity, .critical)
        XCTAssertEqual(AQIRisk.hazardous.severity, .critical)
    }
}

/// Tests for AQIForecast (Models/AirQuality.swift): nearest-hourly-AQI
/// lookup (exact match, within/outside tolerance), the empty fallback
/// value, and daily-max lookup/date-key formatting.
final class AQIForecastTests: XCTestCase {
    /// A timestamp present exactly in `hourly` must return that entry's value directly.
    func testNearestHourlyExactMatch() {
        let forecast = AQIForecast(hourly: [1_000: 5], daily: [:])
        let date = Date(timeIntervalSince1970: 1.0)
        XCTAssertEqual(forecast.nearestHourlyAQI(for: date), 5)
    }

    /// A timestamp within tolerance of an available hour must return that hour's value.
    func testNearestHourlyWithinTolerance() {
        let forecast = AQIForecast(hourly: [1_000: 5, 10_000_000: 9], daily: [:])
        let date = Date(timeIntervalSince1970: 61.0) // 1000ms + 60s
        XCTAssertEqual(forecast.nearestHourlyAQI(for: date, toleranceSeconds: 30 * 60), 5)
    }

    /// A timestamp farther than the tolerance from any available hour must return nil.
    func testNearestHourlyOutsideToleranceReturnsNil() {
        let forecast = AQIForecast(hourly: [1_000: 5], daily: [:])
        let date = Date(timeIntervalSince1970: 3600.0)
        XCTAssertNil(forecast.nearestHourlyAQI(for: date, toleranceSeconds: 0.1))
    }

    /// AQIForecast.empty must have both hourly and daily dictionaries empty.
    func testEmptyForecastIsEmpty() {
        XCTAssertTrue(AQIForecast.empty.hourly.isEmpty)
        XCTAssertTrue(AQIForecast.empty.daily.isEmpty)
    }

    /// dailyAQI(for:) must find the max-AQI entry keyed by the matching date-key.
    func testDailyAQILookup() {
        let key = AQIForecast.dateKey(for: Date(timeIntervalSince1970: 0), timeZone: TimeZone(identifier: "UTC")!)
        let forecast = AQIForecast(hourly: [:], daily: [key: 42])
        XCTAssertEqual(forecast.dailyAQI(for: Date(timeIntervalSince1970: 0), timeZone: TimeZone(identifier: "UTC")!), 42)
    }

    /// dateKey(for:timeZone:) must format the Unix epoch as "1970-01-01" in UTC.
    func testDateKeyFormat() {
        let key = AQIForecast.dateKey(for: Date(timeIntervalSince1970: 0), timeZone: TimeZone(identifier: "UTC")!)
        XCTAssertEqual(key, "1970-01-01")
    }
}
