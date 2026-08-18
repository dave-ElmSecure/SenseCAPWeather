import XCTest
@testable import WeatherStation

final class SenseCAPModelsTests: XCTestCase {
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

    func testMissingOptionalFieldsDecodeAsNil() throws {
        let json = """
        {"code": "0", "data": []}
        """.data(using: .utf8)!

        let decoded = try JSONDecoder().decode(LatestTelemetryResponse.self, from: json)
        XCTAssertNil(decoded.msg)
        XCTAssertEqual(decoded.data?.count, 0)
    }

    func testErrorCodeResponse() throws {
        let json = """
        {"code": "1001", "msg": "device not found"}
        """.data(using: .utf8)!

        let decoded = try JSONDecoder().decode(LatestTelemetryResponse.self, from: json)
        XCTAssertEqual(decoded.code, "1001")
        XCTAssertEqual(decoded.msg, "device not found")
        XCTAssertNil(decoded.data)
    }

    func testPointWithNullMeasurementValueDecodesAsNil() throws {
        let json = """
        {"measurement_value": null, "measurement_id": "4097", "time": "t"}
        """.data(using: .utf8)!

        let point = try JSONDecoder().decode(TelemetryPoint.self, from: json)
        XCTAssertNil(point.measurementValue)
    }

    func testMissingCodeThrows() {
        let json = """
        {"data": []}
        """.data(using: .utf8)!

        XCTAssertThrowsError(try JSONDecoder().decode(LatestTelemetryResponse.self, from: json))
    }
}
