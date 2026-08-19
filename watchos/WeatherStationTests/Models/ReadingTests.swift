import XCTest
@testable import WeatherStation

/// Tests for Reading (Models/Reading.swift): its Identifiable conformance.
final class ReadingTests: XCTestCase {
    /// A Reading's `id` must equal its measurementID.
    func testIdMatchesMeasurementID() {
        let reading = Reading(measurementID: "4097", label: "Air Temperature", unit: "°C", value: 20, display: "20 °C", time: Date())
        XCTAssertEqual(reading.id, "4097")
    }
}
