import XCTest
@testable import SenseCAP_Weather

/// Tests for the Decodable models in Networking/SenseCAPModels.swift:
/// full-response decoding, missing-optional-field handling, an
/// application-level error response, a null measurement value, and a
/// missing required field causing decode failure.
final class SenseCAPModelsTests: XCTestCase {
    /// A complete, well-formed response must decode every field correctly, including a nested channel/point.
    func testDecodesFullResponse() throws {
        let json = """
        {
            "code": "0",
            "msg": "success",
            "data": [
                {
                    "channel_index": 1,
                    "points": [
                        {"measurement_value": 20.5, "measurement_id": "4097", "time": "2024-01-01T00:00:00.000Z"}
                    ]
                }
            ]
        }
        """.data(using: .utf8)!

        let decoded = try JSONDecoder().decode(LatestTelemetryResponse.self, from: json)
        XCTAssertEqual(decoded.code, "0")
        XCTAssertEqual(decoded.msg, "success")
        XCTAssertEqual(decoded.data?.count, 1)
        XCTAssertEqual(decoded.data?.first?.channelIndex, 1)
        let point = try XCTUnwrap(decoded.data?.first?.points?.first)
        XCTAssertEqual(point.measurementId, "4097")
        XCTAssertEqual(point.measurementValue, 20.5)
        XCTAssertEqual(point.time, "2024-01-01T00:00:00.000Z")
    }

    /// A response with no `msg` and an empty `data` array must decode those optional fields as nil/empty rather than failing.
    func testMissingOptionalFieldsDecodeAsNil() throws {
        let json = """
        {"code": "0", "data": []}
        """.data(using: .utf8)!

        let decoded = try JSONDecoder().decode(LatestTelemetryResponse.self, from: json)
        XCTAssertNil(decoded.msg)
        XCTAssertEqual(decoded.data?.count, 0)
    }

    /// A SenseCAP application-level error response (non-"0" code) must still decode, carrying the error code/message with no data.
    func testErrorCodeResponse() throws {
        let json = """
        {"code": "1001", "msg": "device not found"}
        """.data(using: .utf8)!

        let decoded = try JSONDecoder().decode(LatestTelemetryResponse.self, from: json)
        XCTAssertEqual(decoded.code, "1001")
        XCTAssertEqual(decoded.msg, "device not found")
        XCTAssertNil(decoded.data)
    }

    /// A point with a null measurement_value must decode measurementValue as nil rather than failing.
    func testPointWithNullMeasurementValueDecodesAsNil() throws {
        let json = """
        {"measurement_value": null, "measurement_id": "4097", "time": "t"}
        """.data(using: .utf8)!

        let point = try JSONDecoder().decode(TelemetryPoint.self, from: json)
        XCTAssertNil(point.measurementValue)
    }

    /// A response missing the required `code` field must throw a decoding error.
    func testMissingCodeThrows() {
        let json = """
        {"data": []}
        """.data(using: .utf8)!

        XCTAssertThrowsError(try JSONDecoder().decode(LatestTelemetryResponse.self, from: json))
    }
}
