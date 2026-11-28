import XCTest
@testable import SenseCAP_Weather

/// Tests for AirQualityClient (Networking/AirQualityClient.swift), against
/// a mocked URLSession: fetchCurrent()'s success/malformed-response/HTTP-error
/// paths. Trimmed of fetchForecast()/fetchHistory() tests (present in ios/'s
/// equivalent file) since this app's AirQualityClient has no such methods —
/// see its doc comment.
final class AirQualityClientTests: XCTestCase {
    /// The client under test, backed by MockURLProtocol.
    private var client: AirQualityClient!

    /// Creates a fresh AirQualityClient backed by a mocked URLSession for each test.
    override func setUp() {
        super.setUp()
        client = AirQualityClient(urlSession: MockURLProtocol.makeSession())
    }

    /// Clears the shared mock request handler after each test.
    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    /// A successful "current" response must parse into an AirQualityReading with matching aqi/pm2_5/pm10.
    func testFetchCurrentParsesReading() async throws {
        let body = """
        {"current": {"us_aqi": 42, "pm2_5": 5.5, "pm10": 10.1, "time": "2024-01-01T00:00"}}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let reading = try await client.fetchCurrent(latitude: 0, longitude: 0)
        XCTAssertEqual(reading.aqi, 42)
        XCTAssertEqual(reading.pm2_5, 5.5)
        XCTAssertEqual(reading.pm10, 10.1)
    }

    /// A 200 response with no `us_aqi` value must throw AirQualityError.malformedResponse.
    func testFetchCurrentMalformedResponseThrows() async throws {
        MockURLProtocol.requestHandler = { _ in (200, #"{"current": {}}"#.data(using: .utf8)!, [:]) }

        do {
            _ = try await client.fetchCurrent(latitude: 0, longitude: 0)
            XCTFail("expected an error")
        } catch let error as AirQualityError {
            if case .malformedResponse = error {
                // expected
            } else {
                XCTFail("expected .malformedResponse, got \(error)")
            }
        }
    }

    /// A non-200 HTTP response must throw AirQualityError.http carrying that status code.
    func testFetchCurrentHTTPErrorThrows() async throws {
        MockURLProtocol.requestHandler = { _ in (500, Data(), [:]) }

        do {
            _ = try await client.fetchCurrent(latitude: 0, longitude: 0)
            XCTFail("expected an error")
        } catch let error as AirQualityError {
            if case .http(let code) = error {
                XCTAssertEqual(code, 500)
            } else {
                XCTFail("expected .http, got \(error)")
            }
        }
    }

    /// `parseHourlyAQIRange(from:start:end:)` keeps only in-window hours
    /// and skips null values.
    func testParseHourlyAQIRangeKeepsWindow() throws {
        let json = """
        {"hourly":{"time":["2026-01-01T00:00","2026-01-01T01:00","2026-01-01T02:00","2026-01-01T03:00"],
                   "us_aqi":[99,42,null,57]}}
        """
        let formatter = ISO8601DateFormatter()
        let start = formatter.date(from: "2026-01-01T01:00:00Z")!
        let end = formatter.date(from: "2026-01-01T03:00:00Z")!
        let range = try AirQualityClient.parseHourlyAQIRange(from: Data(json.utf8), start: start, end: end)
        XCTAssertEqual(range, ValueRange(min: 42, max: 57))
    }

    /// A response with no `hourly` block throws `.malformedResponse`.
    func testParseHourlyAQIRangeMalformedThrows() {
        XCTAssertThrowsError(try AirQualityClient.parseHourlyAQIRange(from: Data("{}".utf8), start: .distantPast, end: .now)) { error in
            guard case AirQualityError.malformedResponse = error else { return XCTFail("got \(error)") }
        }
    }
}
