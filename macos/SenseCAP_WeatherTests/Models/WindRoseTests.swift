import XCTest
@testable import SenseCAP_Weather

/// Tests for `WindRose` (the same cases as apache/tests/test__wind_rose.py).
final class WindRoseTests: XCTestCase {
    /// A reading at `seconds` past the epoch.
    private func at(_ seconds: TimeInterval, _ value: Double) -> TimedValue {
        TimedValue(date: Date(timeIntervalSince1970: seconds), value: value)
    }

    /// Each speed pairs with the nearest direction within a minute.
    func testPairing() {
        let rose = WindRose(directions: [at(0, 90), at(300, 180)], speeds: [at(1, 3), at(299, 5), at(900, 2)])
        XCTAssertEqual(rose.total, 2)
        XCTAssertEqual(rose.sectors[4], [0, 1, 0, 0, 0])
        XCTAssertEqual(rose.sectors[8], [0, 0, 0, 0, 0].enumerated().map { $0.offset == 2 ? 1 : 0 })
    }

    /// Sectors are centred on compass points; calm goes in the middle.
    func testBinning() {
        let rose = WindRose(pairs: [(359, 1), (11, 3), (12, 9), (180, 0.2)])
        XCTAssertEqual(rose.sectors[0], [1, 1, 0, 0, 0])
        XCTAssertEqual(rose.sectors[1], [0, 0, 0, 0, 1])
        XCTAssertEqual(rose.calm, 1)
        XCTAssertEqual(rose.total, 4)
        XCTAssertEqual(rose.prevailingSector, 0)
        XCTAssertNil(WindRose(pairs: [(0, 0.1)]).prevailingSector)
    }

    /// A month's rose asks for enough records to cover 5-minute readings
    /// (more than the charts' 30-day cap); shorter ranges keep theirs.
    func testLimitCoversTheRange() {
        XCTAssertEqual(WindRose.limit(for: .day), HistoryRange.day.limit)
        XCTAssertEqual(WindRose.limit(for: .week), HistoryRange.week.limit)
        XCTAssertGreaterThanOrEqual(WindRose.limit(for: .month), 30 * 24 * 12)
    }
}
