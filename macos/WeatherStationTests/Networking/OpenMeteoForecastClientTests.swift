import XCTest
@testable import WeatherStation

final class OpenMeteoForecastClientTests: XCTestCase {
    private var client: OpenMeteoForecastClient!

    override func setUp() {
        super.setUp()
        client = OpenMeteoForecastClient(urlSession: MockURLProtocol.makeSession())
    }

    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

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
