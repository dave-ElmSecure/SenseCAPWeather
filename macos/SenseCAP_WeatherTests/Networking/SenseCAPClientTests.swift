import XCTest
@testable import SenseCAP_Weather

/// Tests for SenseCAPClient (Networking/SenseCAPClient.swift), against a
/// mocked URLSession: fetchLatestReadings()'s parsing/sorting/auth-header/
/// error paths, fetchDeviceInfo()'s position/name parsing (including the
/// POST+JSON request shape and the no-position error), and fetchHistory()'s
/// heterogeneous-shape parsing and empty-list handling.
final class SenseCAPClientTests: XCTestCase {
    /// Fake credentials used to construct `client` in each test.
    private var credentials: Credentials!
    /// The client under test, backed by MockURLProtocol.
    private var client: SenseCAPClient!

    /// Creates fresh credentials and a SenseCAPClient backed by a mocked URLSession for each test.
    override func setUp() {
        super.setUp()
        credentials = Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key")
        client = SenseCAPClient(credentials: credentials, urlSession: MockURLProtocol.makeSession())
    }

    /// Clears the shared mock request handler after each test.
    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    /// Multiple channels' readings must be flattened, sorted into the
    /// app's preferred display order, and kept in SenseCAP's own raw unit
    /// (unconverted — conversion now happens at render time, per the
    /// caller's UnitPreferences, not at fetch time; see TileView).
    func testFetchLatestReadingsParsesAndSortsReadings() async throws {
        let body = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 5, "measurement_id": "4105", "time": "2024-01-01T00:00:00.000Z"}]},
            {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "2024-01-01T00:00:00.000Z"}]}
        ]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let readings = try await client.fetchLatestReadings()
        XCTAssertEqual(readings.map(\.measurementID), ["4097", "4105"]) // priority order
        XCTAssertEqual(readings[0].value, 20) // raw Celsius, unconverted
    }

    /// The outgoing request must include the device EUI in its URL and a Basic-auth Authorization header.
    func testFetchLatestReadingsRequestIncludesBasicAuthAndDeviceEUI() async throws {
        let captured = Box<URLRequest>()
        MockURLProtocol.requestHandler = { request in
            captured.value = request
            return (200, #"{"code": "0", "data": []}"#.data(using: .utf8)!, [:])
        }
        _ = try await client.fetchLatestReadings()

        let url = try XCTUnwrap(captured.value?.url)
        XCTAssertTrue(url.absoluteString.contains("device_eui=EUI123"))
        let authHeader = try XCTUnwrap(captured.value?.value(forHTTPHeaderField: "Authorization"))
        XCTAssertTrue(authHeader.hasPrefix("Basic "))
    }

    /// A SenseCAP application-level error response (non-"0" code) must throw SenseCAPError.api carrying SenseCAP's own message.
    func testFetchLatestReadingsApiErrorCode() async throws {
        let body = #"{"code": "1", "msg": "device not found"}"#.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        do {
            _ = try await client.fetchLatestReadings()
            XCTFail("expected an error")
        } catch let error as SenseCAPError {
            if case .api(let message) = error {
                XCTAssertEqual(message, "device not found")
            } else {
                XCTFail("expected .api, got \(error)")
            }
        }
    }

    /// A Rain Accumulation (4213) reading must have its raw since-reset
    /// value replaced with the computed rolling 24-hour total, via one
    /// extra fetchHistory call for that measurement.
    func testFetchLatestReadingsReplacesRainAccumulationWithRollingTotal() async throws {
        let latestBody = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 999, "measurement_id": "4213", "time": "2024-01-01T00:05:00.000Z"}]}
        ]}
        """.data(using: .utf8)!
        let historyBody = """
        {"code": "0", "data": {"list": [
            [[0, "4213"]],
            [[[100, "2024-01-01T00:00:00.000Z"], [102.5, "2024-01-01T00:01:00.000Z"], [105, "2024-01-01T00:02:00.000Z"]]]
        ]}}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { request in
            let isHistory = request.url?.absoluteString.contains("list_telemetry_data") ?? false
            return (200, isHistory ? historyBody : latestBody, [:])
        }

        let readings = try await client.fetchLatestReadings()
        XCTAssertEqual(readings.count, 1)
        XCTAssertEqual(readings[0].measurementID, "4213")
        XCTAssertEqual(readings[0].value, 5.0) // rolling total, not the raw 999
    }

    /// If the extra history fetch needed to compute the rolling total
    /// fails, the Rain Accumulation reading must be omitted entirely
    /// rather than showing the misleading raw since-reset value.
    func testFetchLatestReadingsOmitsRainAccumulationWhenHistoryFetchFails() async throws {
        let latestBody = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 999, "measurement_id": "4213", "time": "t"}]},
            {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "t"}]}
        ]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { request in
            let isHistory = request.url?.absoluteString.contains("list_telemetry_data") ?? false
            return (isHistory ? 500 : 200, isHistory ? Data() : latestBody, [:])
        }

        let readings = try await client.fetchLatestReadings()
        XCTAssertEqual(readings.map(\.measurementID), ["4097"])
    }

    /// When this cycle's reading has no Rain Accumulation measurement at
    /// all, the extra history fetch must never happen.
    func testFetchLatestReadingsSkipsHistoryFetchWhenNoRainAccumulationPresent() async throws {
        let body = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "t"}]}
        ]}
        """.data(using: .utf8)!
        let callCount = Box<Int>()
        callCount.value = 0
        MockURLProtocol.requestHandler = { _ in
            callCount.value = (callCount.value ?? 0) + 1
            return (200, body, [:])
        }

        _ = try await client.fetchLatestReadings()
        XCTAssertEqual(callCount.value, 1)
    }

    /// A non-200 HTTP response must throw SenseCAPError.http carrying that status code.
    func testFetchLatestReadingsHTTPErrorStatus() async throws {
        MockURLProtocol.requestHandler = { _ in (500, Data(), [:]) }

        do {
            _ = try await client.fetchLatestReadings()
            XCTFail("expected an error")
        } catch let error as SenseCAPError {
            if case .http(let code, _) = error {
                XCTAssertEqual(code, 500)
            } else {
                XCTFail("expected .http, got \(error)")
            }
        }
    }

    /// A 200 response whose body isn't valid JSON must throw SenseCAPError.decoding.
    func testFetchLatestReadingsMalformedJSONThrowsDecodingError() async throws {
        MockURLProtocol.requestHandler = { _ in (200, "not json".data(using: .utf8)!, [:]) }

        do {
            _ = try await client.fetchLatestReadings()
            XCTFail("expected an error")
        } catch let error as SenseCAPError {
            if case .decoding = error {
                // expected
            } else {
                XCTFail("expected .decoding, got \(error)")
            }
        }
    }

    /// A complete view_devices record must parse into a DeviceInfo with matching position and name.
    func testFetchDeviceInfoParsesPositionAndName() async throws {
        let body = """
        {"code": "0", "data": [
            {"position": {"latitude": 47.6, "longitude": -122.3}, "device_name": "Backyard"}
        ]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let info = try await client.fetchDeviceInfo()
        XCTAssertEqual(info.position.latitude, 47.6)
        XCTAssertEqual(info.position.longitude, -122.3)
        XCTAssertEqual(info.name, "Backyard")
    }

    /// The fetchDeviceInfo() request must be a POST with an "application/json" Content-Type header.
    func testFetchDeviceInfoRequestIsPOSTWithJSONBody() async throws {
        let captured = Box<URLRequest>()
        let body = """
        {"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { request in
            captured.value = request
            return (200, body, [:])
        }
        _ = try await client.fetchDeviceInfo()

        XCTAssertEqual(captured.value?.httpMethod, "POST")
        XCTAssertEqual(captured.value?.value(forHTTPHeaderField: "Content-Type"), "application/json")
    }

    /// A record with no device_name field must parse to a nil name (not an error).
    func testFetchDeviceInfoMissingNameIsNil() async throws {
        let body = """
        {"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }
        let info = try await client.fetchDeviceInfo()
        XCTAssertNil(info.name)
    }

    /// A record with no position field must throw SenseCAPError.api mentioning "no position on file".
    func testFetchDeviceInfoMissingPositionThrowsAPIError() async throws {
        let body = #"{"code": "0", "data": [{}]}"#.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        do {
            _ = try await client.fetchDeviceInfo()
            XCTFail("expected an error")
        } catch let error as SenseCAPError {
            if case .api(let message) = error {
                XCTAssertTrue(message.contains("no position on file"))
            } else {
                XCTFail("expected .api, got \(error)")
            }
        }
    }

    /// list_telemetry_data's heterogeneous tuple-of-arrays shape must parse
    /// correctly, with points left in SenseCAP's own raw unit (unconverted
    /// — see fetchLatestReadings' test above for why) and sorted ascending
    /// by time.
    func testFetchHistoryParsesHeterogeneousShapeAndSortsAscending() async throws {
        let body = """
        {"code": "0", "data": {"list": [
            [[0, "4097"]],
            [[[10, "2024-01-01T00:02:00.000Z"], [0, "2024-01-01T00:00:00.000Z"]]]
        ]}}
        """.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let points = try await client.fetchHistory(measurementID: "4097", range: .day)
        XCTAssertEqual(points.count, 2)
        XCTAssertEqual(points[0].value, 0) // earlier timestamp first
        XCTAssertEqual(points[1].value, 10)
    }

    /// fetchWindRose must request Wind Direction and Wind Speed over the
    /// range with the rose's own (larger) limit, and pair the two series.
    func testFetchWindRoseRequestsBothMeasurementsAndBins() async throws {
        let requests = RequestLog()
        MockURLProtocol.requestHandler = { request in
            let items = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)?.queryItems ?? []
            let query = Dictionary(uniqueKeysWithValues: items.map { ($0.name, $0.value ?? "") })
            requests.append(query)
            let id = query["measurement_id"] ?? ""
            let value = id == "4104" ? 180 : 5
            let body = #"{"code": "0", "data": {"list": [[[1, "\#(id)"]], [[[\#(value), "2024-01-01T00:00:00.000Z"]]]]}}"#
            return (200, body.data(using: .utf8)!, [:])
        }

        let rose = try await client.fetchWindRose(range: .month)
        XCTAssertEqual(Set(requests.all.compactMap { $0["measurement_id"] }), ["4104", "4105"])
        XCTAssertEqual(requests.all.compactMap { $0["limit"] }, ["12000", "12000"])
        let first = requests.all[0]
        let span = (Int(first["time_end"]!)! - Int(first["time_start"]!)!) / 1000
        XCTAssertEqual(span, 30 * 86400, accuracy: 1)
        XCTAssertEqual(rose.total, 1)
        XCTAssertEqual(rose.prevailingSector, 8) // from the south
    }

    /// A response with no "list" data must return an empty points array rather than throwing.
    func testFetchHistoryEmptyListReturnsEmptyArray() async throws {
        let body = #"{"code": "0", "data": {}}"#.data(using: .utf8)!
        MockURLProtocol.requestHandler = { _ in (200, body, [:]) }

        let points = try await client.fetchHistory(measurementID: "4097", range: .day)
        XCTAssertTrue(points.isEmpty)
    }

    /// An all-measurements list_telemetry_data response must yield each
    /// measurement's min/max, merging a measurement reported on two
    /// channels, and skipping Wind Direction (meaningless as a range) and
    /// Rain Accumulation (computed separately from trailing totals).
    func testParseExtremesComputesPerMeasurementRanges() throws {
        let body = """
        {"code": "0", "data": {"list": [
            [[1, "4097"], [1, "4104"], [1, "4213"], [1, "4101"], [2, "4097"]],
            [
                [[20.5, "2024-01-01T00:00:00.000Z"], [18.0, "2024-01-01T00:05:00.000Z"], [22.0, "2024-01-01T00:10:00.000Z"]],
                [[3, "2024-01-01T00:00:00.000Z"], [358, "2024-01-01T00:05:00.000Z"]],
                [[100, "2024-01-01T00:00:00.000Z"], [105, "2024-01-01T00:05:00.000Z"]],
                [[101325, "2024-01-01T00:00:00.000Z"]],
                [[25.0, "2024-01-01T00:00:00.000Z"]]
            ]
        ]}}
        """.data(using: .utf8)!

        let extremes = try SenseCAPClient.parseExtremes(from: body)
        XCTAssertEqual(extremes["4097"], ValueRange(min: 18.0, max: 25.0))
        XCTAssertEqual(extremes["4101"], ValueRange(min: 101325, max: 101325))
        XCTAssertNil(extremes["4104"])
        XCTAssertNil(extremes["4213"])
        XCTAssertEqual(extremes.count, 2)
    }

    /// A non-"0" SenseCAP code must surface as an API error, not an empty result.
    func testParseExtremesApiErrorThrows() {
        let body = #"{"code": "11", "msg": "bad key"}"#.data(using: .utf8)!
        XCTAssertThrowsError(try SenseCAPClient.parseExtremes(from: body))
    }

    /// ValueRange(of:) must be nil for no values, else the true min/max.
    func testValueRangeOfValues() {
        XCTAssertNil(ValueRange(of: [Double]()))
        XCTAssertEqual(ValueRange(of: [3.0, -1.5, 7.25]), ValueRange(min: -1.5, max: 7.25))
    }

    /// `parseDailySummary(from:)` gives Air Temperature and Barometric
    /// Pressure a 3-hour trend from the same all-measurements response.
    func testParseDailySummaryComputesTrends() throws {
        let json = """
        {"code":"0","data":{"list":[
          [[1,"4097"],[1,"4101"],[1,"4098"]],
          [[[18.0,"2026-01-01T09:00:00.000Z"],[19.0,"2026-01-01T10:30:00.000Z"],[21.5,"2026-01-01T12:00:00.000Z"]],
           [[101500,"2026-01-01T12:00:00.000Z"]],
           [[50,"2026-01-01T09:00:00.000Z"],[60,"2026-01-01T12:00:00.000Z"]]]
        ]}}
        """
        let summary = try SenseCAPClient.parseDailySummary(from: Data(json.utf8))
        XCTAssertEqual(summary.trends, ["4097": ValueTrend(from: 18.0, to: 21.5)])
        XCTAssertEqual(summary.extremes["4098"], ValueRange(min: 50, max: 60))
    }
}

/// Thread-safe record of the query strings a mocked client sent (the
/// mock handler runs off the test's own thread).
private final class RequestLog: @unchecked Sendable {
    /// Guards `queries`.
    private let lock = NSLock()
    /// Each request's query items, in arrival order.
    private var queries: [[String: String]] = []

    /// Records one request's query.
    func append(_ query: [String: String]) { lock.lock(); queries.append(query); lock.unlock() }

    /// Every recorded query so far.
    var all: [[String: String]] { lock.lock(); defer { lock.unlock() }; return queries }
}
