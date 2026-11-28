import XCTest
@testable import SenseCAP_Weather

/// Tests for `StationHealth` and `SenseCAPClient.parseStationStatus(from:)`.
final class StationStatusTests: XCTestCase {
    private let now = Date(timeIntervalSince1970: 1_800_000_000)
    private let healthy = StationStatus(isOnline: true, isBatteryLow: false, batteryPercent: 100, reportIntervalMinutes: 5)

    /// Fresh readings from a healthy station: no warnings.
    func testNoWarningsWhenHealthy() {
        XCTAssertEqual(StationHealth.warnings(latestReading: now.addingTimeInterval(-600), status: healthy, now: now), [])
    }

    /// Readings older than 30 minutes warn, even with no status known.
    func testStaleWarning() {
        let latest = now.addingTimeInterval(-31 * 60)
        XCTAssertEqual(StationHealth.warnings(latestReading: latest, status: nil, now: now), [.stale(since: latest)])
    }

    /// A station that reports every 20 minutes gets three intervals of grace.
    func testStaleThresholdFollowsReportInterval() {
        let slow = StationStatus(isOnline: true, isBatteryLow: false, batteryPercent: nil, reportIntervalMinutes: 20)
        XCTAssertEqual(StationHealth.staleThreshold(for: slow), 60 * 60)
        XCTAssertEqual(StationHealth.warnings(latestReading: now.addingTimeInterval(-45 * 60), status: slow, now: now), [])
    }

    /// Offline and low battery are reported; offline only when not already stale.
    func testOfflineAndBatteryWarnings() {
        let bad = StationStatus(isOnline: false, isBatteryLow: true, batteryPercent: 12, reportIntervalMinutes: 5)
        XCTAssertEqual(StationHealth.warnings(latestReading: now, status: bad, now: now),
                       [.offline, .batteryLow(percent: 12)])
        let latest = now.addingTimeInterval(-3600)
        XCTAssertEqual(StationHealth.warnings(latestReading: latest, status: bad, now: now),
                       [.stale(since: latest), .batteryLow(percent: 12)])
    }

    /// The real response shape (captured from SenseCAP) parses; -1 frequency means unknown.
    func testParseStationStatus() throws {
        let json = #"{"code":"0","data":[{"device_eui":"X","latest_message_time":"2026-11-28T17:20:35.046Z","online_status":1,"battery_status":1,"battery_digit":100,"report_frequency":5}]}"#
        XCTAssertEqual(try SenseCAPClient.parseStationStatus(from: Data(json.utf8)), healthy)
        let low = #"{"code":"0","data":[{"online_status":0,"battery_status":0,"battery_digit":9,"report_frequency":-1}]}"#
        XCTAssertEqual(try SenseCAPClient.parseStationStatus(from: Data(low.utf8)),
                       StationStatus(isOnline: false, isBatteryLow: true, batteryPercent: 9, reportIntervalMinutes: nil))
        XCTAssertThrowsError(try SenseCAPClient.parseStationStatus(from: Data(#"{"code":"0","data":[]}"#.utf8)))
    }
}
