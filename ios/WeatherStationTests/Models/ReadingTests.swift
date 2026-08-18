import XCTest
@testable import WeatherStation

final class HistoryRangeTests: XCTestCase {
    func testSpanSeconds() {
        XCTAssertEqual(HistoryRange.day.spanSeconds, 24 * 3600)
        XCTAssertEqual(HistoryRange.week.spanSeconds, 7 * 24 * 3600)
        XCTAssertEqual(HistoryRange.month.spanSeconds, 30 * 24 * 3600)
    }

    func testLimits() {
        XCTAssertEqual(HistoryRange.day.limit, 600)
        XCTAssertEqual(HistoryRange.week.limit, 3000)
        XCTAssertEqual(HistoryRange.month.limit, 6000)
    }

    func testLabels() {
        XCTAssertEqual(HistoryRange.day.label, "24 Hours")
        XCTAssertEqual(HistoryRange.week.label, "1 Week")
        XCTAssertEqual(HistoryRange.month.label, "1 Month")
    }

    func testIdMatchesRawValue() {
        for range in HistoryRange.allCases {
            XCTAssertEqual(range.id, range.rawValue)
        }
    }
}

final class ReadingTests: XCTestCase {
    func testIdMatchesMeasurementID() {
        let reading = Reading(measurementID: "4097", label: "Air Temperature", unit: "°C", value: 20, display: "20 °C", time: Date())
        XCTAssertEqual(reading.id, "4097")
    }
}
