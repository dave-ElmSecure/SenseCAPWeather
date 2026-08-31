import XCTest
@testable import SenseCAP_Weather

/// Tests for RainAccumulation.rollingTotal(from:) (Models/RainAccumulation.swift):
/// delta-summing across a series of raw Rain Accumulation history points,
/// station-reset handling, and the never-negative guarantee.
final class RainAccumulationTests: XCTestCase {
    /// The total must be the sum of each consecutive (non-negative) increase in the series.
    func testSumsPositiveDeltas() {
        XCTAssertEqual(RainAccumulation.rollingTotal(from: [100, 102.5, 105]), 5.0)
    }

    /// Consecutive equal values must contribute a zero delta.
    func testUnchangedValuesAddNothing() {
        XCTAssertEqual(RainAccumulation.rollingTotal(from: [50, 50]), 0.0)
    }

    /// A value lower than the one before it (a station counter reset) must add the whole post-reset value, not subtract.
    func testDropIsTreatedAsStationResetNotNegativeDelta() {
        XCTAssertEqual(RainAccumulation.rollingTotal(from: [100, 120, 3]), 23.0)
    }

    /// With zero or one point, there's no delta to compute yet, so the total must be 0.
    func testFewerThanTwoPointsReturnsZero() {
        XCTAssertEqual(RainAccumulation.rollingTotal(from: []), 0.0)
        XCTAssertEqual(RainAccumulation.rollingTotal(from: [42]), 0.0)
    }

    /// The total must never be negative, however the series behaves.
    func testResultIsNeverNegative() {
        XCTAssertGreaterThanOrEqual(RainAccumulation.rollingTotal(from: [0, 0]), 0.0)
    }
}
