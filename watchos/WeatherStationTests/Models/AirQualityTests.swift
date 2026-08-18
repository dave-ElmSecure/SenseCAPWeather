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
