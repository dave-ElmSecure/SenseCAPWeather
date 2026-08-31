import XCTest
@testable import SenseCAP_Weather

/// Tests for AQIRisk (Models/AirQuality.swift): EPA tier boundary
/// classification and severity mapping. Trimmed of AQIForecastTests
/// (present in ios/'s equivalent file) since this app has no AQIForecast
/// type — see Models/AirQuality.swift's doc comment.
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
