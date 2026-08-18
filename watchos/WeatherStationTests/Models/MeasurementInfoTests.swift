import XCTest
@testable import WeatherStation

final class MeasurementInfoTests: XCTestCase {
    func testKnownMeasurementReturnsItsInfo() {
        let info = MeasurementInfo.info(for: "4097")
        XCTAssertEqual(info.label, "Air Temperature")
        XCTAssertEqual(info.unit, "°C")
    }

    func testUnknownMeasurementFallsBackToGenericLabel() {
        let info = MeasurementInfo.info(for: "9999")
        XCTAssertEqual(info.label, "Measurement 9999")
        XCTAssertEqual(info.unit, "")
    }

    func testSortKeyOrdersPriorityMeasurementsFirst() {
        XCTAssertLessThan(MeasurementInfo.sortKey("4097") < MeasurementInfo.sortKey("4098") ? 0 : 1, 1)
    }

    func testSortKeyPutsUnlistedMeasurementsLast() {
        let priorityKey = MeasurementInfo.sortKey("4097")
        let unlistedKey = MeasurementInfo.sortKey("9999")
        XCTAssertLessThan(priorityKey.0, unlistedKey.0)
    }

    func testCompassLabelNorth() {
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: 0), "N")
    }

    func testCompassLabelEast() {
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: 90), "E")
    }

    func testCompassLabelWrapsAbove360() {
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: 360), "N")
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: 370), "N")
    }

    func testCompassLabelHandlesNegativeDegrees() {
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: -90), "W")
    }

    func testUVRiskLow() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 0), .low)
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 2.9), .low)
    }

    func testUVRiskModerate() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 3), .moderate)
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 5.9), .moderate)
    }

    func testUVRiskHigh() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 6), .high)
    }

    func testUVRiskVeryHigh() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 8), .veryHigh)
    }

    func testUVRiskExtremeBeyondEleven() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 11), .extreme)
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 20), .extreme)
    }

    func testUVRiskSeverityMapping() {
        XCTAssertEqual(MeasurementInfo.UVRisk.low.severity, .good)
        XCTAssertEqual(MeasurementInfo.UVRisk.moderate.severity, .warning)
        XCTAssertEqual(MeasurementInfo.UVRisk.high.severity, .serious)
        XCTAssertEqual(MeasurementInfo.UVRisk.veryHigh.severity, .critical)
        XCTAssertEqual(MeasurementInfo.UVRisk.extreme.severity, .critical)
    }
}
