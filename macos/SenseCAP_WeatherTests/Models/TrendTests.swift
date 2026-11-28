import XCTest
@testable import SenseCAP_Weather

/// Tests for `Trend` — the 3-hour change shown on the Air Temperature and
/// Barometric Pressure tiles.
final class TrendTests: XCTestCase {
    /// A base time for building synthetic histories.
    private let t0 = Date(timeIntervalSince1970: 1_800_000_000)

    /// Readings every 30 minutes for `hours` hours, with values from `value(i)`.
    private func series(hours: Int, _ value: (Int) -> Double) -> [(date: Date, value: Double)] {
        (0...(hours * 2)).map { (date: t0.addingTimeInterval(Double($0) * 1800), value: value($0)) }
    }

    /// The trend compares the newest reading with the one 3 hours earlier.
    func testTrendUsesReadingThreeHoursBeforeNewest() {
        let points = series(hours: 6) { Double($0) } // newest index 12 → value 12; 3h earlier is index 6
        XCTAssertEqual(Trend.trend(from: points), ValueTrend(from: 6, to: 12))
    }

    /// With less than ~3 hours of history (beyond the tolerance), there's no trend.
    func testNoTrendWithoutEnoughHistory() {
        let points = series(hours: 2) { Double($0) }
        XCTAssertNil(Trend.trend(from: points))
        XCTAssertNil(Trend.trend(from: []))
    }

    /// A reading up to 45 minutes off the 3-hour mark still counts; further off doesn't.
    func testToleranceAroundThreeHourMark() {
        let newest = (date: t0.addingTimeInterval(4 * 3600), value: 10.0)
        let near = (date: t0.addingTimeInterval(4 * 3600 - 3 * 3600 - 40 * 60), value: 7.0) // 3h40m before
        XCTAssertEqual(Trend.trend(from: [near, newest]), ValueTrend(from: 7, to: 10))
        let far = (date: t0.addingTimeInterval(4 * 3600 - 3 * 3600 - 50 * 60), value: 7.0) // 3h50m before
        XCTAssertNil(Trend.trend(from: [far, newest]))
    }

    /// Changes under the measurement's steady threshold read as steady.
    func testDirectionUsesSteadyThresholds() {
        XCTAssertEqual(Trend.direction(of: ValueTrend(from: 101_000, to: 101_050), measurementID: "4101"), .steady)
        XCTAssertEqual(Trend.direction(of: ValueTrend(from: 101_000, to: 101_200), measurementID: "4101"), .rising)
        XCTAssertEqual(Trend.direction(of: ValueTrend(from: 20, to: 19.2), measurementID: "4097"), .falling)
        XCTAssertEqual(Trend.direction(of: ValueTrend(from: 20, to: 20.3), measurementID: "4097"), .steady)
    }

    /// The text converts both ends into the user's units before subtracting
    /// (so °F changes have no +32 offset), with 2 decimals for inHg.
    func testDisplayStringConvertsUnits() {
        let prefs = UnitPreferences(temperature: .fahrenheit, pressure: .hPa, speed: .metersPerSecond)
        XCTAssertEqual(Trend.displayString(of: ValueTrend(from: 101_000, to: 101_120), measurementID: "4101",
                                           unit: "Pa", preferences: prefs), "+1.2 hPa in 3h")
        XCTAssertEqual(Trend.displayString(of: ValueTrend(from: 20, to: 18), measurementID: "4097",
                                           unit: "°C", preferences: prefs), "−3.6 °F in 3h")
        let inHg = UnitPreferences(temperature: .celsius, pressure: .inHg, speed: .metersPerSecond)
        XCTAssertEqual(Trend.displayString(of: ValueTrend(from: 101_325, to: 101_325), measurementID: "4101",
                                           unit: "Pa", preferences: inHg), "0.00 inHg in 3h")
    }
}
