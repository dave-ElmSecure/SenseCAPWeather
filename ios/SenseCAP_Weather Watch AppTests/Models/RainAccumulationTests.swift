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

    /// Each trailing total covers only the 24 hours ending at its point,
    /// points before `displayStart` are dropped, and a counter reset is
    /// never read as negative rain.
    func testTrailingTotalsOverWindow() {
        let hour: TimeInterval = 3600
        let t0 = Date(timeIntervalSince1970: 1_000_000)
        let points: [(date: Date, value: Double)] = [
            (t0, 10.0),                         // lead-in only
            (t0.addingTimeInterval(12 * hour), 12.0),
            (t0.addingTimeInterval(24 * hour), 15.0),
            (t0.addingTimeInterval(30 * hour), 1.0), // reset: +1.0
            (t0.addingTimeInterval(48 * hour), 1.0),
        ]
        let totals = RainAccumulation.trailingTotals(from: points, displayStart: t0.addingTimeInterval(24 * hour))
        // At 24h: window starts at t0 (inclusive) → 15 - 10 = 5.
        // At 30h: window starts at 6h → first in-window is 12h: 3 + 1 = 4.
        // At 48h: window starts at 24h → from 24h: 0 + 1 + 0 = 1.
        XCTAssertEqual(totals, [5.0, 4.0, 1.0])
    }

    /// No points at or after `displayStart` gives no totals.
    func testTrailingTotalsEmptyWhenNothingDisplayed() {
        let t0 = Date(timeIntervalSince1970: 1_000_000)
        XCTAssertEqual(RainAccumulation.trailingTotals(from: [(t0, 1.0)], displayStart: t0.addingTimeInterval(1)), [])
    }
}
