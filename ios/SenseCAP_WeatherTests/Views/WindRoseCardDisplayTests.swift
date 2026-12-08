import XCTest
@testable import SenseCAP_Weather

/// Tests for `WindRoseCard.display(...)`, which decides whether the Wind
/// Rose card shows its chart, a spinner, a "couldn't load" line, or a
/// "no wind readings" line.
final class WindRoseCardDisplayTests: XCTestCase {
    /// A rose with no samples: what an empty 24 hours loads as.
    private let emptyRose = WindRose(directions: [], speeds: [])
    /// A rose with one sample.
    private let oneSampleRose = WindRose(pairs: [(90, 3)])

    /// Shorthand for `WindRoseCard.display` with everything else off.
    private func display(_ shown: WindRose?, _ range: HistoryRange = .day, loading: Bool = false,
                         failed: Bool = false, dayFailed: Bool = false) -> WindRoseCard.Display {
        WindRoseCard.display(shown: shown, range: range, loading: loading, failed: failed, dayFailed: dayFailed)
    }

    /// The bug: a 24-hour fetch that succeeded with no readings must say so,
    /// not spin forever.
    func testEmptyDayShowsNoReadings() {
        XCTAssertEqual(display(emptyRose), .empty)
    }

    /// Before the 24-hour fetch has finished, the card spins.
    func testDayNotYetLoadedSpins() {
        XCTAssertEqual(display(nil), .loading)
    }

    /// A failed 24-hour fetch with nothing to fall back on says so.
    func testDayFailedShowsFailure() {
        XCTAssertEqual(display(nil, dayFailed: true), .failed)
    }

    /// A rose with samples shows the chart, even while a refetch runs.
    func testRoseWithSamplesShowsChart() {
        XCTAssertEqual(display(oneSampleRose), .chart)
        XCTAssertEqual(display(oneSampleRose, .week, loading: true), .chart)
    }

    /// Longer ranges: spin while loading, then fail or say empty.
    func testLongerRanges() {
        XCTAssertEqual(display(nil, .week, loading: true), .loading)
        XCTAssertEqual(display(nil, .month, failed: true), .failed)
        XCTAssertEqual(display(emptyRose, .week), .empty)
    }

    /// `dayFailed` only concerns the 24-hour range.
    func testDayFailedIgnoredForLongerRanges() {
        XCTAssertEqual(display(emptyRose, .week, dayFailed: true), .empty)
    }
}
