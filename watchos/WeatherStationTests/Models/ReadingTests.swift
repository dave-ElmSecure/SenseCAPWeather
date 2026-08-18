import XCTest
@testable import WeatherStation

final class ReadingTests: XCTestCase {
    func testIdMatchesMeasurementID() {
        let reading = Reading(measurementID: "4097", label: "Air Temperature", unit: "°C", value: 20, display: "20 °C", time: Date())
        XCTAssertEqual(reading.id, "4097")
    }
}
