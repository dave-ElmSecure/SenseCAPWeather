import XCTest
@testable import WeatherStation

/// Tests for HistoryRange (Models/Reading.swift): its span/limit/label
/// values per preset range, and Identifiable conformance.
final class HistoryRangeTests: XCTestCase {
    /// Each range's `spanSeconds` must match its documented lookback window.
    func testSpanSeconds() {
        XCTAssertEqual(HistoryRange.day.spanSeconds, 24 * 3600)
        XCTAssertEqual(HistoryRange.week.spanSeconds, 7 * 24 * 3600)
        XCTAssertEqual(HistoryRange.month.spanSeconds, 30 * 24 * 3600)
    }

    /// Each range's `limit` must match its documented record-count safety cap.
    func testLimits() {
        XCTAssertEqual(HistoryRange.day.limit, 600)
        XCTAssertEqual(HistoryRange.week.limit, 3000)
        XCTAssertEqual(HistoryRange.month.limit, 6000)
    }

    /// Each range's `label` must match its expected human-readable display text.
    func testLabels() {
        XCTAssertEqual(HistoryRange.day.label, "24 Hours")
        XCTAssertEqual(HistoryRange.week.label, "1 Week")
        XCTAssertEqual(HistoryRange.month.label, "1 Month")
    }

    /// Every case's `id` (Identifiable conformance) must equal its raw string value.
    func testIdMatchesRawValue() {
        for range in HistoryRange.allCases {
            XCTAssertEqual(range.id, range.rawValue)
        }
    }
}

/// Tests for Reading (Models/Reading.swift): its Identifiable conformance.
final class ReadingTests: XCTestCase {
    /// A Reading's `id` must equal its measurementID.
    func testIdMatchesMeasurementID() {
        let reading = Reading(measurementID: "4097", label: "Air Temperature", unit: "°C", value: 20, display: "20 °C", time: Date())
        XCTAssertEqual(reading.id, "4097")
    }
}
