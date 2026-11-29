import XCTest
@testable import SenseCAP_Weather

/// Tests for Models/RainAccumulation.swift: rollingTotal(from:)'s
/// delta-summing across a series of raw Rain Accumulation history points,
/// station-reset handling, and the never-negative guarantee — plus
/// trailingTotals(from:window:displayStart:)'s re-expression of that same
/// raw series as the trailing-window totals the history chart plots.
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

    // MARK: - trailingTotals(from:window:displayStart:)

    /// A 10-reading fixture spaced one hour apart, whose raw values are the
    /// worked example this chart shape was specified with: an accumulator
    /// reading 1, 3, 3, 5, 10, 10, 10, 10, 11, 11.
    ///
    /// - Parameter start: Time of the first reading; each subsequent reading
    ///   is one hour later.
    /// - Returns: Ten `HistoryPoint`s, ascending by time.
    private func exampleSeries(start: Date) -> [HistoryPoint] {
        [1, 3, 3, 5, 10, 10, 10, 10, 11, 11].enumerated().map { index, value in
            HistoryPoint(date: start.addingTimeInterval(Double(index) * 3600), value: Double(value))
        }
    }

    /// Each point must report the rain that fell in the trailing window
    /// ending at it — i.e. its own accumulator value minus the value three
    /// readings back, for the 3-hour window used here.
    func testEachPointIsItsOwnTrailingWindowTotal() {
        let start = Date(timeIntervalSince1970: 0)
        let totals = RainAccumulation.trailingTotals(
            from: exampleSeries(start: start),
            window: 3 * 3600,
            displayStart: start.addingTimeInterval(3 * 3600) // first point with a full window behind it
        )
        XCTAssertEqual(totals.map(\.value), [4, 7, 7, 5, 0, 1, 1])
    }

    /// Readings before `displayStart` must still count toward later points'
    /// windows, but must not themselves be returned — that's what lets the
    /// leftmost plotted point have a full window behind it.
    func testLeadInPointsAreUsedButNotReturned() {
        let start = Date(timeIntervalSince1970: 0)
        let displayStart = start.addingTimeInterval(8 * 3600)
        let totals = RainAccumulation.trailingTotals(
            from: exampleSeries(start: start),
            window: 3 * 3600,
            displayStart: displayStart
        )
        XCTAssertEqual(totals.count, 2)
        XCTAssertEqual(totals.map(\.date), [displayStart, displayStart.addingTimeInterval(3600)])
        // Both windows reach back into the dropped lead-in readings: 11 - 10.
        XCTAssertEqual(totals.map(\.value), [1, 1])
    }

    /// The newest point must equal `rollingTotal(from:)` over that same
    /// trailing window — that's what makes the chart's last point agree with
    /// the "Rain (Last 24h)" tile.
    func testNewestPointMatchesRollingTotalOverTheSameWindow() {
        let start = Date(timeIntervalSince1970: 0)
        let series = exampleSeries(start: start)
        let totals = RainAccumulation.trailingTotals(from: series, window: 3 * 3600, displayStart: start)
        // The last three readings' worth of window: values 10, 11, 11.
        XCTAssertEqual(totals.last?.value, RainAccumulation.rollingTotal(from: [10, 11, 11]))
    }

    /// A point without a full window of history behind it must report only
    /// what it can see, rather than counting the raw since-reset accumulator
    /// value as rain that fell in the window.
    func testPointsWithoutAFullWindowUnderReportRatherThanCountingTheAccumulator() {
        let start = Date(timeIntervalSince1970: 0)
        let totals = RainAccumulation.trailingTotals(from: exampleSeries(start: start), window: 3 * 3600, displayStart: start)
        // The first reading has nothing before it: 0, not its own value of 1.
        XCTAssertEqual(totals.first?.value, 0)
        XCTAssertEqual(totals.map(\.value), [0, 2, 2, 4, 7, 7, 5, 0, 1, 1])
    }

    /// A station counter reset inside a window must not produce negative
    /// rainfall — the post-reset reading counts whole, exactly as
    /// `rollingTotal(from:)` treats it.
    func testStationResetInsideAWindowNeverGoesNegative() {
        let start = Date(timeIntervalSince1970: 0)
        let series = [100.0, 120.0, 5.0, 6.0].enumerated().map { index, value in
            HistoryPoint(date: start.addingTimeInterval(Double(index) * 3600), value: value)
        }
        let totals = RainAccumulation.trailingTotals(from: series, window: 2 * 3600, displayStart: start)
        XCTAssertEqual(totals.map(\.value), [0, 20, 25, 6])
        XCTAssertTrue(totals.allSatisfy { $0.value >= 0 })
    }

    /// An empty series must produce no points rather than failing.
    func testEmptySeriesReturnsNoPoints() {
        XCTAssertTrue(RainAccumulation.trailingTotals(from: [], displayStart: Date(timeIntervalSince1970: 0)).isEmpty)
    }

    // MARK: - total(from:in:)

    /// The total for a window must be the rain between its first and last
    /// readings — readings outside it (the chart's lead-in included) must
    /// be ignored.
    func testTotalCountsOnlyReadingsInsideTheWindow() {
        let start = Date(timeIntervalSince1970: 0)
        // Readings at hours 2...5 are 3, 5, 10, 10: 7 mm fell between them.
        let window = start.addingTimeInterval(2 * 3600)...start.addingTimeInterval(5 * 3600)
        XCTAssertEqual(RainAccumulation.total(from: exampleSeries(start: start), in: window), 7)
    }

    /// The whole series' window must give the same figure as rollingTotal(from:) over every value.
    func testTotalOverTheWholeSeriesMatchesRollingTotal() {
        let start = Date(timeIntervalSince1970: 0)
        let series = exampleSeries(start: start)
        let window = series.first!.date...series.last!.date
        XCTAssertEqual(RainAccumulation.total(from: series, in: window), RainAccumulation.rollingTotal(from: series.map(\.value)))
    }

    /// A station reset inside the window must count the post-reset reading as new rain, not as negative rain.
    func testTotalAcrossAStationResetNeverGoesNegative() {
        let start = Date(timeIntervalSince1970: 0)
        let series = [100.0, 120, 3].enumerated().map { HistoryPoint(date: start.addingTimeInterval(Double($0.offset) * 3600), value: $0.element) }
        XCTAssertEqual(RainAccumulation.total(from: series, in: start...start.addingTimeInterval(2 * 3600)), 23)
    }

    /// A window holding one reading has nothing to measure a change from (0); one holding none has no figure at all (nil).
    func testTotalForAWindowWithOneOrNoReadings() {
        let start = Date(timeIntervalSince1970: 0)
        let series = exampleSeries(start: start)
        XCTAssertEqual(RainAccumulation.total(from: series, in: start...start.addingTimeInterval(60)), 0)
        XCTAssertNil(RainAccumulation.total(from: series, in: start.addingTimeInterval(60)...start.addingTimeInterval(120)))
    }
}
