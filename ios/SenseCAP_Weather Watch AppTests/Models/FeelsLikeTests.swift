import XCTest
@testable import SenseCAP_Weather

/// Tests for `FeelsLike` — expected values computed independently from the
/// NWS wind-chill and heat-index formulas.
final class FeelsLikeTests: XCTestCase {
    /// Cold and windy: wind chill.
    func testWindChill() {
        XCTAssertEqual(FeelsLike.temperatureC(airC: -10, humidity: 80, windMetersPerSecond: 10), -20.3)
    }

    /// Hot: heat index, including NWS's low-humidity adjustment.
    func testHeatIndex() {
        XCTAssertEqual(FeelsLike.temperatureC(airC: 35, humidity: 50, windMetersPerSecond: 1), 40.7)
        XCTAssertEqual(FeelsLike.temperatureC(airC: 30, humidity: 90, windMetersPerSecond: 2), 40.8)
        XCTAssertEqual(FeelsLike.temperatureC(airC: 40, humidity: 10, windMetersPerSecond: 1), 36.7)
    }

    /// Mild weather, or too little wind / no humidity data: no feels-like line.
    func testNotApplicable() {
        XCTAssertNil(FeelsLike.temperatureC(airC: 20, humidity: 50, windMetersPerSecond: 5))
        XCTAssertNil(FeelsLike.temperatureC(airC: 5, humidity: 90, windMetersPerSecond: 0.5))
        XCTAssertNil(FeelsLike.temperatureC(airC: 35, humidity: nil, windMetersPerSecond: 1))
        XCTAssertNil(FeelsLike.temperatureC(airC: -10, humidity: 80, windMetersPerSecond: nil))
    }
}
