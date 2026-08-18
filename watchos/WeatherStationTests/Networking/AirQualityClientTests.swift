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
}
