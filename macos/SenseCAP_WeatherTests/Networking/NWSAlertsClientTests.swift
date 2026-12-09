import XCTest
@testable import SenseCAP_Weather

/// Tests for NWSAlertsClient (Networking/NWSAlertsClient.swift), against a
/// mocked URLSession: the request URL and headers, a normal response, the
/// out-of-coverage HTTP 400 (no alerts, not an error), and other failures.
final class NWSAlertsClientTests: XCTestCase {
    /// The client under test, backed by MockURLProtocol.
    private var client: NWSAlertsClient!

    /// Creates a fresh client backed by a mocked URLSession for each test.
    override func setUp() {
        super.setUp()
        client = NWSAlertsClient(urlSession: MockURLProtocol.makeSession())
    }

    /// Clears the shared mock request handler after each test.
    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    /// A one-alert response that ends far in the future.
    private static let oneAlertBody = """
    {"features": [{"properties": {"event": "Wind Advisory", "headline": "h", "severity": "Severe",
                                  "ends": "2099-01-01T00:00:00+00:00"}}]}
    """.data(using: .utf8)!

    /// The URL asks for actual alerts at the rounded point.
    func testAlertsURL() async {
        let url = await client.alertsURL(latitude: 47.123456, longitude: -122.987654)
        XCTAssertEqual(url.absoluteString, "https://api.weather.gov/alerts/active?point=47.1235,-122.9877&status=actual")
    }

    /// A 200 response is normalized, and the request carries NWS's required User-Agent and the GeoJSON Accept header.
    func testFetchActiveParsesAlertsAndSendsHeaders() async throws {
        let seen = Box<URLRequest>()
        MockURLProtocol.requestHandler = { request in
            seen.value = request
            return (200, Self.oneAlertBody, [:])
        }
        let alerts = try await client.fetchActive(latitude: 47.6, longitude: -122.3)
        XCTAssertEqual(alerts.map(\.event), ["Wind Advisory"])
        XCTAssertEqual(alerts.first?.severity, .severe)
        XCTAssertTrue(seen.value?.value(forHTTPHeaderField: "User-Agent")?.contains("SenseCAP_WeatherApp") ?? false)
        XCTAssertEqual(seen.value?.value(forHTTPHeaderField: "Accept"), "application/geo+json")
    }

    /// NWS's 400 for a point outside its coverage means no alerts, not an error.
    func testOutOfCoverageReturnsNoAlerts() async throws {
        MockURLProtocol.requestHandler = { _ in (400, Data("{\"detail\": \"out of bounds\"}".utf8), [:]) }
        let alerts = try await client.fetchActive(latitude: 51.5, longitude: -0.1)
        XCTAssertEqual(alerts, [])
    }

    /// Any other non-200 status throws NWSError.http with that status.
    func testServerErrorThrows() async {
        MockURLProtocol.requestHandler = { _ in (503, Data(), [:]) }
        do {
            _ = try await client.fetchActive(latitude: 47.6, longitude: -122.3)
            XCTFail("expected an error")
        } catch NWSError.http(let code) {
            XCTAssertEqual(code, 503)
        } catch {
            XCTFail("unexpected error \(error)")
        }
    }
}
