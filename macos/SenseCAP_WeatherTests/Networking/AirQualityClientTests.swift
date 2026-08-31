import XCTest
@testable import SenseCAP_Weather

/// Tests for AirQualityClient (Networking/AirQualityClient.swift), against
/// a mocked URLSession: fetchCurrent()'s success/malformed-response/HTTP-error
/// paths, fetchForecast()'s hourly/daily bucketing, and fetchHistory()'s
/// window filtering.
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

    /// A forecast response must bucket hourly points individually and reduce them to a per-date maximum in `daily`.
    func testFetchForecastBucketsHourlyAndDaily() async throws {
        let body = """
        {"hourly": {"time": ["2024-01-01T05:00", "2024-01-01T10:00"], "us_aqi": [30, 60]}}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let forecast = try await client.fetchForecast(latitude: 0, longitude: 0, timeZone: TimeZone(identifier: "UTC")!)
        XCTAssertEqual(forecast.hourly.count, 2)
        XCTAssertEqual(forecast.daily["2024-01-01"], 60)
    }

    /// fetchHistory() must exclude points outside the requested range's window, keeping only in-window points.
    func testFetchHistoryFiltersToWindow() async throws {
        let now = Date()
        let inWindowFormatted = Self.formatted(now.addingTimeInterval(-3600))
        let outOfWindowFormatted = Self.formatted(now.addingTimeInterval(-10 * 24 * 3600))
        let body = """
        {"hourly": {"time": ["\(outOfWindowFormatted)", "\(inWindowFormatted)"], "us_aqi": [10, 20]}}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let points = try await client.fetchHistory(latitude: 0, longitude: 0, range: .day)
        XCTAssertEqual(points.count, 1)
        XCTAssertEqual(points[0].value, 20)
    }

    /// Formats a Date as Open-Meteo's naive "yyyy-MM-dd'T'HH:mm" UTC timestamp string, for building test fixture JSON.
    private static func formatted(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm"
        formatter.timeZone = TimeZone(identifier: "UTC")
        return formatter.string(from: date)
    }
}
