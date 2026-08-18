import XCTest
@testable import WeatherStation

final class SenseCAPClientTests: XCTestCase {
    private var credentials: Credentials!
    private var client: SenseCAPClient!

    override func setUp() {
        super.setUp()
        credentials = Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key")
        client = SenseCAPClient(credentials: credentials, urlSession: MockURLProtocol.makeSession())
    }

    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    func testFetchLatestReadingsParsesAndSortsReadings() async throws {
        let body = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 5, "measurement_id": "4105", "time": "2024-01-01T00:00:00.000Z"}]},
            {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "2024-01-01T00:00:00.000Z"}]}
        ]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let readings = try await client.fetchLatestReadings()
        XCTAssertEqual(readings.map(\.measurementID), ["4097", "4105"]) // priority order
        XCTAssertEqual(readings[0].display, "20 °C / 68 °F")
    }

    func testFetchLatestReadingsRequestIncludesBasicAuthAndDeviceEUI() async throws {
        let captured = Box<URLRequest>()
        MockURLProtocol.requestHandler = { request in
            captured.value = request
            return (200, #"{"code": "0", "data": []}"#.data(using: .utf8)!, [:])
        }
        _ = try await client.fetchLatestReadings()

        let url = try XCTUnwrap(captured.value?.url)
        XCTAssertTrue(url.absoluteString.contains("device_eui=EUI123"))
        let authHeader = try XCTUnwrap(captured.value?.value(forHTTPHeaderField: "Authorization"))
        XCTAssertTrue(authHeader.hasPrefix("Basic "))
    }

    func testFetchLatestReadingsApiErrorCode() async throws {
        let body = #"{"code": "1", "msg": "device not found"}"#.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        do {
            _ = try await client.fetchLatestReadings()
            XCTFail("expected an error")
        } catch let error as SenseCAPError {
            if case .api(let message) = error {
                XCTAssertEqual(message, "device not found")
            } else {
                XCTFail("expected .api, got \(error)")
            }
        }
    }

    func testFetchLatestReadingsHTTPErrorStatus() async throws {
        MockURLProtocol.requestHandler = { _ in (500, Data(), [:]) }

        do {
            _ = try await client.fetchLatestReadings()
            XCTFail("expected an error")
        } catch let error as SenseCAPError {
            if case .http(let code, _) = error {
                XCTAssertEqual(code, 500)
            } else {
                XCTFail("expected .http, got \(error)")
            }
        }
    }

    func testFetchLatestReadingsMalformedJSONThrowsDecodingError() async throws {
        MockURLProtocol.requestHandler = { _ in (200, "not json".data(using: .utf8)!, [:]) }

        do {
            _ = try await client.fetchLatestReadings()
            XCTFail("expected an error")
        } catch let error as SenseCAPError {
            if case .decoding = error {
                // expected
            } else {
                XCTFail("expected .decoding, got \(error)")
            }
        }
    }

    func testFetchDeviceInfoParsesPositionAndName() async throws {
        let body = """
        {"code": "0", "data": [
            {"position": {"latitude": 47.6, "longitude": -122.3}, "device_name": "Backyard"}
        ]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let info = try await client.fetchDeviceInfo()
        XCTAssertEqual(info.position.latitude, 47.6)
        XCTAssertEqual(info.position.longitude, -122.3)
        XCTAssertEqual(info.name, "Backyard")
    }

    func testFetchDeviceInfoRequestIsPOSTWithJSONBody() async throws {
        let captured = Box<URLRequest>()
        let body = """
        {"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { request in
            captured.value = request
            return (200, body, [:])
        }
        _ = try await client.fetchDeviceInfo()

        XCTAssertEqual(captured.value?.httpMethod, "POST")
        XCTAssertEqual(captured.value?.value(forHTTPHeaderField: "Content-Type"), "application/json")
    }

    func testFetchDeviceInfoMissingNameIsNil() async throws {
        let body = """
        {"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }
        let info = try await client.fetchDeviceInfo()
        XCTAssertNil(info.name)
    }

    func testFetchDeviceInfoMissingPositionThrowsAPIError() async throws {
        let body = #"{"code": "0", "data": [{}]}"#.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        do {
            _ = try await client.fetchDeviceInfo()
            XCTFail("expected an error")
        } catch let error as SenseCAPError {
            if case .api(let message) = error {
                XCTAssertTrue(message.contains("no position on file"))
            } else {
                XCTFail("expected .api, got \(error)")
            }
        }
    }

    func testFetchHistoryParsesHeterogeneousShapeAndSortsAscending() async throws {
        let body = """
        {"code": "0", "data": {"list": [
            [[0, "4097"]],
            [[[10, "2024-01-01T00:02:00.000Z"], [0, "2024-01-01T00:00:00.000Z"]]]
        ]}}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let points = try await client.fetchHistory(measurementID: "4097", range: .day)
        XCTAssertEqual(points.count, 2)
        XCTAssertEqual(points[0].value, 32.0) // 0C -> 32F, earlier timestamp first
        XCTAssertEqual(points[1].value, 50.0) // 10C -> 50F
    }

    func testFetchHistoryEmptyListReturnsEmptyArray() async throws {
        let body = #"{"code": "0", "data": {}}"#.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let points = try await client.fetchHistory(measurementID: "4097", range: .day)
        XCTAssertTrue(points.isEmpty)
    }
}
