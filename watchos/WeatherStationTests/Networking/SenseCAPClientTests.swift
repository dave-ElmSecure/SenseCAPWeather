import XCTest
@testable import WeatherStation

/// Tests for SenseCAPClient (Networking/SenseCAPClient.swift), against a
/// mocked URLSession: fetchLatestReadings()'s parsing/sorting/auth-header/
/// error paths (mirrors ios/'s equivalent suite), plus parseDeviceInfo()'s
/// position/name parsing and error paths tested directly as a pure
/// function rather than through fetchDeviceInfo() end-to-end — see
/// MockURLProtocol's doc comment for why the POST leg isn't mocked here.
final class SenseCAPClientTests: XCTestCase {
    /// Fake credentials used to construct `client` in each test.
    private var credentials: Credentials!
    /// The client under test, backed by MockURLProtocol.
    private var client: SenseCAPClient!

    /// Creates fresh credentials and a SenseCAPClient backed by a mocked URLSession for each test.
    override func setUp() {
        super.setUp()
        credentials = Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key")
        client = SenseCAPClient(credentials: credentials, urlSession: MockURLProtocol.makeSession())
    }

    /// Clears the shared mock request handler after each test.
    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    /// Multiple channels' readings must be flattened, sorted into the
    /// app's preferred display order, and kept in SenseCAP's own raw unit
    /// (unconverted — conversion now happens at render time, per the
    /// caller's UnitPreferences, not at fetch time; see ReadingRowView).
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
        XCTAssertEqual(readings[0].value, 20) // raw Celsius, unconverted
    }

    /// The outgoing request must include the device EUI in its URL and a Basic-auth Authorization header.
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

    /// A SenseCAP application-level error response (non-"0" code) must throw SenseCAPError.api carrying SenseCAP's own message.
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

    /// A non-200 HTTP response must throw SenseCAPError.http carrying that status code.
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

    /// A complete view_devices record must parse into a DeviceInfo with matching position and name.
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

    /// A record with no device_name field must parse to a nil name (not an error).
    func testParseDeviceInfoMissingNameIsNil() throws {
        let body = #"{"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}"#.data(using: .utf8)!
        let info = try SenseCAPClient.parseDeviceInfo(from: body, deviceEUI: "EUI123")
        XCTAssertNil(info.name)
    }

    /// A record with no position field must throw SenseCAPError.api mentioning "no position on file".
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

    /// A SenseCAP application-level error response (non-"0" code) must throw SenseCAPError.api carrying SenseCAP's own message.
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

    /// A body that isn't valid JSON must throw SenseCAPError.malformedResponse.
    func testParseDeviceInfoMalformedBodyThrowsMalformedResponse() {
        XCTAssertThrowsError(try SenseCAPClient.parseDeviceInfo(from: "not json".data(using: .utf8)!, deviceEUI: "EUI123")) { error in
            guard let senseCAPError = error as? SenseCAPError, case .malformedResponse = senseCAPError else {
                XCTFail("expected .malformedResponse, got \(error)")
                return
            }
        }
    }

    /// An empty `data` array (SenseCAP knows nothing about this device) must throw SenseCAPError.api mentioning the device EUI.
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
