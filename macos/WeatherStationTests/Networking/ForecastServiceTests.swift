import XCTest
@testable import WeatherStation

final class ForecastServiceTests: XCTestCase {
    private var service: ForecastService!

    override func setUp() {
        super.setUp()
        service = ForecastService(urlSession: MockURLProtocol.makeSession())
    }

    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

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
