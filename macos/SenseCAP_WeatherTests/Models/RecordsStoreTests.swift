import XCTest
@testable import SenseCAP_Weather

/// Tests for `DayRecord`, `StationRecords` and `RecordsStore` (mirroring
/// apache/tests/test__records.py).
final class RecordsStoreTests: XCTestCase {
    /// 2024-01-01 00:00 UTC.
    private let day = Date(timeIntervalSince1970: 1704067200)

    /// A UTC calendar.
    private var utc: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: "UTC")!
        return c
    }

    /// High/low, top gust, and rain that ignores a station reset.
    func testDaySummary() {
        let series: [String: [TimedValue]] = [
            "4097": [.init(date: day.addingTimeInterval(1), value: 3), .init(date: day.addingTimeInterval(2), value: -1.5),
                     .init(date: day.addingTimeInterval(-1), value: -20)],
            "4191": [.init(date: day.addingTimeInterval(1), value: 9), .init(date: day.addingTimeInterval(3), value: 12.5)],
            "4213": [10, 11, 0, 0.5].enumerated().map { .init(date: day.addingTimeInterval(Double($0.offset + 1)), value: $0.element) },
        ]
        let record = DayRecord(series: series, start: day, end: day.addingTimeInterval(86400))
        XCTAssertEqual(record, DayRecord(tmax: 3, tmin: -1.5, gust: 12.5, rain: 1.5))
    }

    /// Records pick the extreme day; month degree days only count this month.
    func testRecords() {
        let records = StationRecords(days: [
            "2023-12-31": DayRecord(tmax: 30, tmin: 20, gust: 20, rain: 9),
            "2024-01-01": DayRecord(tmax: 10, tmin: -5, gust: 5, rain: 0),
            "2024-01-02": DayRecord(),
        ], today: "2024-01-02")
        XCTAssertEqual(records.high, .init(value: 30, day: "2023-12-31"))
        XCTAssertEqual(records.low, .init(value: -5, day: "2024-01-01"))
        XCTAssertEqual(records.wettest, .init(value: 9, day: "2023-12-31"))
        XCTAssertEqual(records.since, "2023-12-31")
        XCTAssertEqual(records.dayCount, 2)
        XCTAssertEqual(records.monthHeating, 18.333 - 2.5, accuracy: 0.01)
    }

    /// Missing days run newest first; today's summary counts toward records.
    func testStoreMissingDaysAndToday() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = RecordsStore(deviceEUI: "A1", directory: dir, calendar: utc)
        let now = day.addingTimeInterval(12 * 3600)
        let missing = await store.missingDays(now: now)
        XCTAssertEqual(missing.count, RecordsStore.historyDays)
        XCTAssertEqual(store.dayKey(missing[0]), "2023-12-31")
        let records = await store.records(todaySeries: ["4097": [.init(date: day.addingTimeInterval(60), value: 41)]], now: now)
        XCTAssertEqual(records.high, .init(value: 41, day: "2024-01-01"))
    }
}
