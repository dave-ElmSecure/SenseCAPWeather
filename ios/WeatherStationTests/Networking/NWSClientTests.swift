import XCTest
@testable import WeatherStation

final class NWSClientTests: XCTestCase {
    private var client: NWSClient!

    override func setUp() {
        super.setUp()
        client = NWSClient(urlSession: MockURLProtocol.makeSession())
    }

    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    private static let pointsBody = """
    {"properties": {"forecast": "https://api.weather.gov/gridpoints/X/1,2/forecast",
                     "forecastHourly": "https://api.weather.gov/gridpoints/X/1,2/forecast/hourly"}}
    """.data(using: .utf8)!

    func testFetchHourlyParsesPeriodsAndTruncates() async throws {
        var periodsJSON = "["
        for hour in 0..<30 {
            periodsJSON += """
            {"startTime": "2024-01-01T\(String(format: "%02d", hour)):00:00+00:00", "temperature": 50,
             "temperatureUnit": "F", "shortForecast": "Sunny", "isDaytime": true,
             "probabilityOfPrecipitation": {"value": 10}},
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
        XCTAssertEqual(callCount.value, 2)
    }

    func testFetchDailyPairsDayAndNightPeriods() async throws {
        let periodsJSON = """
        [
            {"startTime": "2024-01-01T06:00:00+00:00", "temperature": 70, "temperatureUnit": "F",
             "shortForecast": "Sunny", "isDaytime": true},
            {"startTime": "2024-01-01T18:00:00+00:00", "temperature": 50, "temperatureUnit": "F",
             "shortForecast": "Clear", "isDaytime": false}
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
    }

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

    func testRequestIncludesUserAgentHeader() async throws {
        let captured = Box<URLRequest>()
        MockURLProtocol.requestHandler = { request in
            captured.value = request
            return (200, Self.pointsBody, [:])
        }
        _ = try? await client.fetchHourly(latitude: 0, longitude: 0)
        let userAgent = try XCTUnwrap(captured.value?.value(forHTTPHeaderField: "User-Agent"))
        XCTAssertTrue(userAgent.contains("WeatherStationApp"))
    }
}
