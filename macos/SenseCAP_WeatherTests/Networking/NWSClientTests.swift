import XCTest
@testable import SenseCAP_Weather

/// Tests for NWSClient (Networking/NWSClient.swift), against a mocked
/// URLSession: hourly period parsing/truncation (and its 2-request
/// /points-then-grid pattern), daily day/night period pairing, the
/// no-forecast-URLs and HTTP-error failure paths, and the required
/// User-Agent header.
final class NWSClientTests: XCTestCase {
    /// The client under test, backed by MockURLProtocol.
    private var client: NWSClient!

    /// Creates a fresh NWSClient backed by a mocked URLSession for each test.
    override func setUp() {
        super.setUp()
        client = NWSClient(urlSession: MockURLProtocol.makeSession())
    }

    /// Clears the shared mock request handler after each test.
    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    /// Shared fixture body for the /points grid-URL lookup, reused by every test below.
    private static let pointsBody = """
    {"properties": {"forecast": "https://api.weather.gov/gridpoints/X/1,2/forecast",
                     "forecastHourly": "https://api.weather.gov/gridpoints/X/1,2/forecast/hourly"}}
    """.data(using: .utf8)!

    /// A 30-period hourly response must truncate to the requested 24 hours, and the fetch must take exactly 2 requests (/points, then the hourly grid).
    func testFetchHourlyParsesPeriodsAndTruncates() async throws {
        var periodsJSON = "["
        for hour in 0..<30 {
            periodsJSON += """
            {"startTime": "2024-01-01T\(String(format: "%02d", hour)):00:00+00:00", "temperature": 50,
             "temperatureUnit": "F", "shortForecast": "Sunny", "isDaytime": true,
             "probabilityOfPrecipitation": {"value": 10},
             "windSpeed": "10 mph", "windDirection": "NW", "windGust": "20 mph"},
            """
        }
        periodsJSON.removeLast()
        periodsJSON += "]"
        let hourlyBody = "{\"properties\": {\"periods\": \(periodsJSON)}}".data(using: .utf8)!

        let callCount = Box<Int>()
        callCount.value = 0
        MockURLProtocol.requestHandler = { request in
            callCount.value = (callCount.value ?? 0) + 1
            if request.url!.absoluteString.contains("/points/") {
                return (200, Self.pointsBody, [:])
            }
            return (200, hourlyBody, [:])
        }

        let periods = try await client.fetchHourly(latitude: 47.6, longitude: -122.3, hours: 24)
        XCTAssertEqual(periods.count, 24)
        XCTAssertEqual(periods[0].iconKey, .sun)
        XCTAssertEqual(periods[0].pop, 10)
        XCTAssertEqual(periods[0].windSpeed, "10 mph")
        XCTAssertEqual(periods[0].windDirection, "NW")
        XCTAssertEqual(periods[0].windGust, "20 mph")
        XCTAssertEqual(callCount.value, 2)
    }

    /// A day period and its matching night period must merge into one daily entry with both high and low set, wind sourced from the day period.
    func testFetchDailyPairsDayAndNightPeriods() async throws {
        let periodsJSON = """
        [
            {"startTime": "2024-01-01T06:00:00+00:00", "temperature": 70, "temperatureUnit": "F",
             "shortForecast": "Sunny", "isDaytime": true,
             "windSpeed": "10 mph", "windDirection": "NW", "windGust": "20 mph"},
            {"startTime": "2024-01-01T18:00:00+00:00", "temperature": 50, "temperatureUnit": "F",
             "shortForecast": "Clear", "isDaytime": false,
             "windSpeed": "5 mph", "windDirection": "N"}
        ]
        """
        let dailyBody = "{\"properties\": {\"periods\": \(periodsJSON)}}".data(using: .utf8)!

        MockURLProtocol.requestHandler = { request in
            if request.url!.absoluteString.contains("/points/") {
                return (200, Self.pointsBody, [:])
            }
            return (200, dailyBody, [:])
        }

        let days = try await client.fetchDaily(latitude: 47.6, longitude: -122.3, days: 7)
        XCTAssertEqual(days.count, 1)
        XCTAssertEqual(days[0].high, 70)
        XCTAssertEqual(days[0].low, 50)
        XCTAssertEqual(days[0].windSpeed, "10 mph")
        XCTAssertEqual(days[0].windDirection, "NW")
        XCTAssertEqual(days[0].windGust, "20 mph")
    }

    /// A /points response with no forecast URLs (out-of-coverage coordinate) must throw NWSError.noForecastForLocation.
    func testMissingGridURLsThrowsNoForecastForLocation() async throws {
        MockURLProtocol.requestHandler = { _ in (200, #"{"properties": {}}"#.data(using: .utf8)!, [:]) }

        do {
            _ = try await client.fetchHourly(latitude: 0, longitude: 0)
            XCTFail("expected an error")
        } catch let error as NWSError {
            if case .noForecastForLocation = error {
                // expected
            } else {
                XCTFail("expected .noForecastForLocation, got \(error)")
            }
        }
    }

    /// A non-200 HTTP response must throw NWSError.http carrying that status code.
    func testHTTPErrorStatusThrows() async throws {
        MockURLProtocol.requestHandler = { _ in (503, Data(), [:]) }

        do {
            _ = try await client.fetchHourly(latitude: 0, longitude: 0)
            XCTFail("expected an error")
        } catch let error as NWSError {
            if case .http(let code) = error {
                XCTAssertEqual(code, 503)
            } else {
                XCTFail("expected .http, got \(error)")
            }
        }
    }

    /// Every outgoing request must include a User-Agent header identifying this app, as NWS requires.
    func testRequestIncludesUserAgentHeader() async throws {
        let captured = Box<URLRequest>()
        MockURLProtocol.requestHandler = { request in
            captured.value = request
            return (200, Self.pointsBody, [:])
        }
        _ = try? await client.fetchHourly(latitude: 0, longitude: 0)
        let userAgent = try XCTUnwrap(captured.value?.value(forHTTPHeaderField: "User-Agent"))
        XCTAssertTrue(userAgent.contains("SenseCAP_WeatherApp"))
    }
}
