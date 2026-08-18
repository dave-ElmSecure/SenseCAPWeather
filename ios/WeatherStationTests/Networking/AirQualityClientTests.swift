import XCTest
@testable import WeatherStation

final class AirQualityClientTests: XCTestCase {
    private var client: AirQualityClient!

    override func setUp() {
        super.setUp()
        client = AirQualityClient(urlSession: MockURLProtocol.makeSession())
    }

    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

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

    func testFetchForecastBucketsHourlyAndDaily() async throws {
        let body = """
        {"hourly": {"time": ["2024-01-01T05:00", "2024-01-01T10:00"], "us_aqi": [30, 60]}}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let forecast = try await client.fetchForecast(latitude: 0, longitude: 0, timeZone: TimeZone(identifier: "UTC")!)
        XCTAssertEqual(forecast.hourly.count, 2)
        XCTAssertEqual(forecast.daily["2024-01-01"], 60)
    }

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

    private static func formatted(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm"
        formatter.timeZone = TimeZone(identifier: "UTC")
        return formatter.string(from: date)
    }
}
