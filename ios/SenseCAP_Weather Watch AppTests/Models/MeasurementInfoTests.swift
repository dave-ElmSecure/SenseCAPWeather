import XCTest
@testable import SenseCAP_Weather

/// Tests for MeasurementInfo (Models/Measurement.swift): known/unknown
/// measurement lookup, sort-key ordering, compass-label conversion
/// (including wraparound and negative degrees), and UV Index risk
/// classification/severity mapping.
final class MeasurementInfoTests: XCTestCase {
    /// A known measurement_id must return its registered label/unit.
    func testKnownMeasurementReturnsItsInfo() {
        let info = MeasurementInfo.info(for: "4097")
        XCTAssertEqual(info.label, "Air Temperature")
        XCTAssertEqual(info.unit, "°C")
    }

    /// An unknown measurement_id must fall back to a generic "Measurement <id>" label with an empty unit.
    func testUnknownMeasurementFallsBackToGenericLabel() {
        let info = MeasurementInfo.info(for: "9999")
        XCTAssertEqual(info.label, "Measurement 9999")
        XCTAssertEqual(info.unit, "")
    }

    /// Two prioritized measurements must sort in the same relative order as the priority list.
    func testSortKeyOrdersPriorityMeasurementsFirst() {
        XCTAssertLessThan(MeasurementInfo.sortKey("4097") < MeasurementInfo.sortKey("4098") ? 0 : 1, 1)
    }

    /// A prioritized measurement must sort before an unlisted one.
    func testSortKeyPutsUnlistedMeasurementsLast() {
        let priorityKey = MeasurementInfo.sortKey("4097")
        let unlistedKey = MeasurementInfo.sortKey("9999")
        XCTAssertLessThan(priorityKey.0, unlistedKey.0)
    }

    /// 0 degrees must map to "N".
    func testCompassLabelNorth() {
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: 0), "N")
    }

    /// 90 degrees must map to "E".
    func testCompassLabelEast() {
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: 90), "E")
    }

    /// 360 and values above it must wrap back around to "N".
    func testCompassLabelWrapsAbove360() {
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: 360), "N")
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: 370), "N")
    }

    /// A negative bearing must normalize correctly (e.g. -90 degrees is due west).
    func testCompassLabelHandlesNegativeDegrees() {
        XCTAssertEqual(MeasurementInfo.compassLabel(forDegrees: -90), "W")
    }

    /// UV Index values 0 up to (but not including) 3 must classify as .low.
    func testUVRiskLow() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 0), .low)
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 2.9), .low)
    }

    /// UV Index values 3 up to (but not including) 6 must classify as .moderate.
    func testUVRiskModerate() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 3), .moderate)
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 5.9), .moderate)
    }

    /// UV Index 6 must classify as .high.
    func testUVRiskHigh() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 6), .high)
    }

    /// UV Index 8 must classify as .veryHigh.
    func testUVRiskVeryHigh() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 8), .veryHigh)
    }

    /// UV Index 11 and above must classify as .extreme.
    func testUVRiskExtremeBeyondEleven() {
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 11), .extreme)
        XCTAssertEqual(MeasurementInfo.uvRisk(forIndex: 20), .extreme)
    }

    /// Each UVRisk case must map to its documented Severity badge tier.
    func testUVRiskSeverityMapping() {
        XCTAssertEqual(MeasurementInfo.UVRisk.low.severity, .good)
        XCTAssertEqual(MeasurementInfo.UVRisk.moderate.severity, .warning)
        XCTAssertEqual(MeasurementInfo.UVRisk.high.severity, .serious)
        XCTAssertEqual(MeasurementInfo.UVRisk.veryHigh.severity, .critical)
        XCTAssertEqual(MeasurementInfo.UVRisk.extreme.severity, .critical)
    }
}
