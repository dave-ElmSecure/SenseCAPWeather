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

    // fetchDeviceInfo() itself is a thin wrapper around postFetch() (a POST
    // with an httpBody) + parseDeviceInfo() — see MockURLProtocol's doc
    // comment for why the POST leg specifically isn't mocked end-to-end on
    // watchOS. parseDeviceInfo() is pure and covers all the same branches.

    func testParseDeviceInfoParsesPositionAndName() throws {
        let body = """
        {"code": "0", "data": [
            {"position": {"latitude": 47.6, "longitude": -122.3}, "device_name": "Backyard"}
        ]}
        """.data(using: .utf8)!

        let info = try SenseCAPClient.parseDeviceInfo(from: body, deviceEUI: "EUI123")
        XCTAssertEqual(info.position.latitude, 47.6)
        XCTAssertEqual(info.position.longitude, -122.3)
        XCTAssertEqual(info.name, "Backyard")
    }

    func testParseDeviceInfoMissingNameIsNil() throws {
        let body = #"{"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}"#.data(using: .utf8)!
        let info = try SenseCAPClient.parseDeviceInfo(from: body, deviceEUI: "EUI123")
        XCTAssertNil(info.name)
    }

    func testParseDeviceInfoMissingPositionThrowsAPIError() {
        let body = #"{"code": "0", "data": [{}]}"#.data(using: .utf8)!
        XCTAssertThrowsError(try SenseCAPClient.parseDeviceInfo(from: body, deviceEUI: "EUI123")) { error in
            guard let senseCAPError = error as? SenseCAPError, case .api(let message) = senseCAPError else {
                XCTFail("expected .api, got \(error)")
                return
            }
            XCTAssertTrue(message.contains("no position on file"))
        }
    }

    func testParseDeviceInfoErrorCodeThrowsAPIError() {
        let body = #"{"code": "1", "msg": "device not found"}"#.data(using: .utf8)!
        XCTAssertThrowsError(try SenseCAPClient.parseDeviceInfo(from: body, deviceEUI: "EUI123")) { error in
            guard let senseCAPError = error as? SenseCAPError, case .api(let message) = senseCAPError else {
                XCTFail("expected .api, got \(error)")
                return
            }
            XCTAssertEqual(message, "device not found")
        }
    }

    func testParseDeviceInfoMalformedBodyThrowsMalformedResponse() {
        XCTAssertThrowsError(try SenseCAPClient.parseDeviceInfo(from: "not json".data(using: .utf8)!, deviceEUI: "EUI123")) { error in
            guard let senseCAPError = error as? SenseCAPError, case .malformedResponse = senseCAPError else {
                XCTFail("expected .malformedResponse, got \(error)")
                return
            }
        }
    }

    func testParseDeviceInfoNoDeviceRecordThrowsAPIError() {
        let body = #"{"code": "0", "data": []}"#.data(using: .utf8)!
        XCTAssertThrowsError(try SenseCAPClient.parseDeviceInfo(from: body, deviceEUI: "EUI123")) { error in
            guard let senseCAPError = error as? SenseCAPError, case .api(let message) = senseCAPError else {
                XCTFail("expected .api, got \(error)")
                return
            }
            XCTAssertTrue(message.contains("EUI123"))
        }
    }
}
