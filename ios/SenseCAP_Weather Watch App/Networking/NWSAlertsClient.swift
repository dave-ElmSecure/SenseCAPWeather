import Foundation

/// Failure modes `NWSAlertsClient.fetchActive` can throw. The watch app has
/// no NWS forecast client, so unlike ios/ (which reuses NWSClient.swift's
/// `NWSError`) it declares its own — same cases, same messages.
enum NWSError: LocalizedError {
    /// NWS responded with a non-200, non-400 HTTP status; carries the code.
    case http(Int)
    /// The request couldn't be completed at all (network-level failure).
    case network(Error)
    /// The response wasn't an HTTP response.
    case malformedResponse

    var errorDescription: String? {
        switch self {
        case .http(let code):
            return "National Weather Service returned HTTP \(code)."
        case .network(let error):
            return "Could not reach the National Weather Service: \(error.localizedDescription)"
        case .malformedResponse:
            return "National Weather Service returned an unexpected response shape."
        }
    }
}

/// National Weather Service active alerts for a coordinate — mirrors
/// apache/cgi-bin/_nws_alerts.py's get_active_alerts(). Free, no API key,
/// US-only. A copy of ios/'s NWSAlertsClient; the watch dashboard calls it
/// with the station's SenseCAP position (see DevicePosition).
actor NWSAlertsClient {
    /// Base URL for the National Weather Service API.
    private let host = "https://api.weather.gov"
    /// Identifies this app to NWS, which asks every client for a User-Agent;
    /// the watchOS twin of
    /// the iOS app's string.
    private let userAgent = "SenseCAP_WeatherApp-watchOS/1.0 (self-hosted personal weather dashboard)"
    /// The session requests go through — `.shared` for real callers; tests
    /// inject one backed by MockURLProtocol.
    private let urlSession: URLSession

    /// - Parameter urlSession: Session to perform requests on. Defaults to `.shared`.
    init(urlSession: URLSession = .shared) {
        self.urlSession = urlSession
    }

    /// The /alerts/active URL for a coordinate.
    ///
    /// - Parameters:
    ///   - latitude: Decimal degrees.
    ///   - longitude: Decimal degrees.
    /// - Returns: `.../alerts/active?point=<lat>,<lon>&status=actual`, the
    ///   point rounded to 4 decimal places (the most NWS accepts).
    func alertsURL(latitude: Double, longitude: Double) -> URL {
        var components = URLComponents(string: "\(host)/alerts/active")!
        components.queryItems = [
            URLQueryItem(name: "point", value: "\(Self.rounded(latitude)),\(Self.rounded(longitude))"),
            URLQueryItem(name: "status", value: "actual"),
        ]
        return components.url!
    }

    /// Formats a coordinate to at most 4 decimal places, without trailing zeros.
    ///
    /// - Parameter value: Decimal degrees.
    /// - Returns: e.g. "47.1235" for 47.123456, "47.6" for 47.6.
    private static func rounded(_ value: Double) -> String {
        let scaled = (value * 10_000).rounded() / 10_000
        return String(format: "%.4f", scaled)
            .replacingOccurrences(of: "0+$", with: "", options: .regularExpression)
            .replacingOccurrences(of: "\\.$", with: "", options: .regularExpression)
    }

    /// Fetches the alerts in force for a coordinate.
    ///
    /// - Parameters:
    ///   - latitude: Decimal degrees.
    ///   - longitude: Decimal degrees.
    ///   - now: Passed to `NWSAlert.normalize`; tests pass a fixed value.
    /// - Returns: The normalized alerts (see `NWSAlert.normalize`), possibly
    ///   empty. A point outside NWS coverage (NWS answers HTTP 400) also
    ///   returns [], since there's nothing NWS could warn about there.
    /// - Throws: `NWSError.network` if NWS couldn't be reached, or
    ///   `NWSError.http` for any other non-200 status.
    func fetchActive(latitude: Double, longitude: Double, now: Date = Date()) async throws -> [NWSAlert] {
        var request = URLRequest(url: alertsURL(latitude: latitude, longitude: longitude))
        request.setValue(userAgent, forHTTPHeaderField: "User-Agent")
        request.setValue("application/geo+json", forHTTPHeaderField: "Accept")
        request.timeoutInterval = 15

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await urlSession.data(for: request)
        } catch {
            throw NWSError.network(error)
        }
        guard let http = response as? HTTPURLResponse else { throw NWSError.malformedResponse }
        if http.statusCode == 400 { return [] }
        guard http.statusCode == 200 else { throw NWSError.http(http.statusCode) }
        return NWSAlert.normalize(data, now: now)
    }
}
