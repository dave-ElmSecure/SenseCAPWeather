import XCTest
@testable import SenseCAP_Weather

/// Tests for `DerivedValues`, against NWS tables and FAO-56 worked examples
/// (the same cases as apache/tests/test__derived.py).
final class DerivedValuesTests: XCTestCase {
    /// 90 °F at 70 % is 106 °F; none below 80 °F.
    func testHeatIndex() {
        XCTAssertEqual(DerivedValues.heatIndexC(airC: 32.22, humidity: 70)! * 9 / 5 + 32, 106, accuracy: 1)
        XCTAssertNil(DerivedValues.heatIndexC(airC: 25, humidity: 90))
        XCTAssertNil(DerivedValues.heatIndexC(airC: nil, humidity: 50))
    }

    /// 20 °F in a 15 mph wind is 6 °F; none above 50 °F or under 3 mph.
    func testWindChill() {
        XCTAssertEqual(DerivedValues.windChillC(airC: -6.67, windMetersPerSecond: 15 / 2.236936)! * 9 / 5 + 32, 6, accuracy: 1)
        XCTAssertNil(DerivedValues.windChillC(airC: 12, windMetersPerSecond: 10))
        XCTAssertNil(DerivedValues.windChillC(airC: 0, windMetersPerSecond: 1))
    }

    /// A 5–15 °C day is 8.33 heating degree days.
    func testDegreeDays() {
        let dd = DerivedValues.degreeDays(minC: 5, maxC: 15)
        XCTAssertEqual(dd.heating, 8.333, accuracy: 0.01)
        XCTAssertEqual(dd.cooling, 0)
    }

    /// FAO-56 examples 8 and 20.
    func testRadiationAndET0() {
        XCTAssertEqual(DerivedValues.extraterrestrialRadiation(latitude: -20, dayOfYear: 246), 32.2, accuracy: 0.1)
        XCTAssertEqual(DerivedValues.extraterrestrialRadiation(latitude: 80, dayOfYear: 355), 0)
        XCTAssertEqual(DerivedValues.hargreavesET0(minC: 14.8, maxC: 26.6, latitude: 45.72, dayOfYear: 196), 5.0, accuracy: 0.1)
    }
}
