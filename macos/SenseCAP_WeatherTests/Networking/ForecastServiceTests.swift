import XCTest
@testable import SenseCAP_Weather

/// Tests for ForecastService (Networking/ForecastService.swift): using NWS
/// when it succeeds, and falling back to Open-Meteo (for both hourly and
/// daily) when NWS fails, against a mocked URLSession.
final class ForecastServiceTests: XCTestCase {
    /// The service under test, backed by MockURLProtocol.
    private var service: ForecastService!

    /// Creates a fresh ForecastService backed by a mocked URLSession for each test.
    override func setUp() {
        super.setUp()
        service = ForecastService(urlSession: MockURLProtocol.makeSession())
    }

    /// Clears the shared mock request handler after each test.
    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    /// When NWS's /points and hourly-forecast requests both succeed, the service must return NWS's data without falling back.
    func testUsesNWSWhenItSucceeds() async throws {
        let pointsBody = """
        {"properties": {"forecast": "https://api.weather.gov/gridpoints/X/1,2/forecast",
                         "forecastHourly": "https://api.weather.gov/gridpoints/X/1,2/forecast/hourly"}}
        """.data(using: .utf8)!
        let hourlyBody = """
        {"properties": {"periods": [{"startTime": "2024-01-01T00:00:00+00:00", "temperature": 70,
                          "temperatureUnit": "F", "shortForecast": "Sunny", "isDaytime": true}]}}
        """.data(using: .utf8)!

        MockURLProtocol.requestHandler = { request in
            if request.url!.absoluteString.contains("api.weather.gov/points") {
                return (200, pointsBody, [:])
            }
            return (200, hourlyBody, [:])
        }

        let periods = try await service.fetchHourly(latitude: 47.6, longitude: -122.3, hours: 1)
        XCTAssertEqual(periods.count, 1)
        XCTAssertEqual(periods[0].temperature, 70)
    }

    /// When the NWS request fails (e.g. 503), the service must fall back to Open-Meteo's hourly forecast.
    func testFallsBackToOpenMeteoWhenNWSFails() async throws {
        let openMeteoBody = """
        {"hourly": {"time": ["2024-01-01T00:00"], "temperature_2m": [55], "weather_code": [3], "is_day": [1]}}
        """.data(using: .utf8)!

        MockURLProtocol.requestHandler = { request in
            if request.url!.absoluteString.contains("api.weather.gov") {
                return (503, Data(), [:])
            }
            return (200, openMeteoBody, [:])
        }

        let periods = try await service.fetchHourly(latitude: 47.6, longitude: -122.3, hours: 1)
        XCTAssertEqual(periods.count, 1)
        XCTAssertEqual(periods[0].temperature, 55)
        XCTAssertEqual(periods[0].unit, "F")
    }

    /// When the NWS request fails, the service must also fall back to Open-Meteo for the daily forecast.
    func testFallsBackForDailyForecastToo() async throws {
        let openMeteoBody = """
        {"daily": {"time": ["2024-01-01"], "temperature_2m_max": [80], "temperature_2m_min": [60], "weather_code": [0]}}
        """.data(using: .utf8)!

        MockURLProtocol.requestHandler = { request in
            if request.url!.absoluteString.contains("api.weather.gov") {
                return (503, Data(), [:])
            }
            return (200, openMeteoBody, [:])
        }

        let days = try await service.fetchDaily(latitude: 47.6, longitude: -122.3, days: 1)
        XCTAssertEqual(days.count, 1)
        XCTAssertEqual(days[0].high, 80)
    }
}
