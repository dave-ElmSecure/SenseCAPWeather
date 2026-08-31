import XCTest
@testable import SenseCAP_Weather

/// Tests for OpenMeteoForecastClient (Networking/OpenMeteoForecastClient.swift),
/// against a mocked URLSession: WMO-code parsing and hour-count truncation,
/// daily high/low/condition parsing, malformed-response/HTTP-error paths,
/// and tolerance of a shorter-than-expected parallel array via the safe subscript.
final class OpenMeteoForecastClientTests: XCTestCase {
    /// The client under test, backed by MockURLProtocol.
    private var client: OpenMeteoForecastClient!

    /// Creates a fresh OpenMeteoForecastClient backed by a mocked URLSession for each test.
    override func setUp() {
        super.setUp()
        client = OpenMeteoForecastClient(urlSession: MockURLProtocol.makeSession())
    }

    /// Clears the shared mock request handler after each test.
    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    /// A valid hourly response must map WMO codes to icon keys and truncate to the requested hour count.
    func testFetchHourlyParsesWMOCodesAndTruncates() async throws {
        let body = """
        {"hourly": {
            "time": ["2024-01-01T00:00", "2024-01-01T01:00"],
            "temperature_2m": [50, 52],
            "weather_code": [0, 61],
            "is_day": [1, 0],
            "precipitation_probability": [0, 40]
        }}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let periods = try await client.fetchHourly(latitude: 0, longitude: 0, hours: 1)
        XCTAssertEqual(periods.count, 1)
        XCTAssertEqual(periods[0].iconKey, .sun)
        XCTAssertEqual(periods[0].temperature, 50)
    }

    /// A valid daily response must parse the high/low temperatures and map the WMO code to an icon/shortForecast.
    func testFetchDailyParsesHighLowAndCode() async throws {
        let body = """
        {"daily": {
            "time": ["2024-01-01"],
            "temperature_2m_max": [75],
            "temperature_2m_min": [55],
            "weather_code": [61]
        }}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let days = try await client.fetchDaily(latitude: 0, longitude: 0, days: 7)
        XCTAssertEqual(days.count, 1)
        XCTAssertEqual(days[0].high, 75)
        XCTAssertEqual(days[0].low, 55)
        XCTAssertEqual(days[0].iconKey, .rain)
        XCTAssertEqual(days[0].shortForecast, "Rain")
    }

    /// A wind gust well above the sustained speed must format both as "<mph> mph" text, direction converted to a compass label.
    func testFetchHourlyFormatsWindAndGustAboveThreshold() async throws {
        let body = """
        {"hourly": {
            "time": ["2024-01-01T00:00"],
            "temperature_2m": [50],
            "weather_code": [0],
            "is_day": [1],
            "wind_speed_10m": [10],
            "wind_gusts_10m": [25],
            "wind_direction_10m": [315]
        }}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let periods = try await client.fetchHourly(latitude: 0, longitude: 0, hours: 1)
        XCTAssertEqual(periods[0].windSpeed, "10 mph")
        XCTAssertEqual(periods[0].windDirection, "NW")
        XCTAssertEqual(periods[0].windGust, "25 mph")
    }

    /// A gust within 10 mph of the sustained speed (Open-Meteo always reports one) must be omitted, unlike NWS's own windGust field.
    func testFetchHourlyOmitsGustBelowThreshold() async throws {
        let body = """
        {"hourly": {
            "time": ["2024-01-01T00:00"],
            "temperature_2m": [50],
            "weather_code": [0],
            "is_day": [1],
            "wind_speed_10m": [10],
            "wind_gusts_10m": [14],
            "wind_direction_10m": [315]
        }}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let periods = try await client.fetchHourly(latitude: 0, longitude: 0, hours: 1)
        XCTAssertEqual(periods[0].windSpeed, "10 mph")
        XCTAssertNil(periods[0].windGust)
    }

    /// A daily response's wind fields must parse the same way as the hourly ones.
    func testFetchDailyParsesWind() async throws {
        let body = """
        {"daily": {
            "time": ["2024-01-01"],
            "temperature_2m_max": [75],
            "temperature_2m_min": [55],
            "weather_code": [61],
            "wind_speed_10m_max": [12],
            "wind_gusts_10m_max": [30],
            "wind_direction_10m_dominant": [180]
        }}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let days = try await client.fetchDaily(latitude: 0, longitude: 0, days: 7)
        XCTAssertEqual(days[0].windSpeed, "12 mph")
        XCTAssertEqual(days[0].windDirection, "S")
        XCTAssertEqual(days[0].windGust, "30 mph")
    }

    /// A 200 response whose body isn't valid JSON must throw OpenMeteoForecastError.malformedResponse.
    func testMalformedResponseThrows() async throws {
        MockURLProtocol.requestHandler = { _ in (200, "not json".data(using: .utf8)!, [:]) }

        do {
            _ = try await client.fetchHourly(latitude: 0, longitude: 0)
            XCTFail("expected an error")
        } catch let error as OpenMeteoForecastError {
            if case .malformedResponse = error {
                // expected
            } else {
                XCTFail("expected .malformedResponse, got \(error)")
            }
        }
    }

    /// A non-200 HTTP response must throw OpenMeteoForecastError.http carrying that status code.
    func testHTTPErrorThrows() async throws {
        MockURLProtocol.requestHandler = { _ in (500, Data(), [:]) }

        do {
            _ = try await client.fetchDaily(latitude: 0, longitude: 0)
            XCTFail("expected an error")
        } catch let error as OpenMeteoForecastError {
            if case .http(let code) = error {
                XCTAssertEqual(code, 500)
            } else {
                XCTFail("expected .http, got \(error)")
            }
        }
    }

    /// A `weather_code` array shorter than `time` must not crash — the missing index falls back to code 0 (Clear) via the safe subscript.
    func testMismatchedArrayLengthsAreToleratedViaSafeSubscript() async throws {
        // "codes" is shorter than "time" — index 1 should just fall back to 0 (Clear).
        let body = """
        {"hourly": {
            "time": ["2024-01-01T00:00", "2024-01-01T01:00"],
            "temperature_2m": [50, 52],
            "weather_code": [61],
            "is_day": [1, 1]
        }}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let periods = try await client.fetchHourly(latitude: 0, longitude: 0, hours: 2)
        XCTAssertEqual(periods.count, 2)
        XCTAssertEqual(periods[1].iconKey, .sun) // code fell back to 0 (Clear) -> sun
    }
}
