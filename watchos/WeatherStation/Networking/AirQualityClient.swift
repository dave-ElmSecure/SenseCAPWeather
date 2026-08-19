import Foundation

/// Failure modes `AirQualityClient`'s methods can throw.
enum AirQualityError: LocalizedError {
    /// Open-Meteo responded with a non-200 HTTP status; carries the status code.
    case http(Int)
    /// The request couldn't be completed at all (network-level failure).
    case network(Error)
    /// The response wasn't shaped the way this client expects.
    case malformedResponse

    var errorDescription: String? {
        switch self {
        case .http(let code):
            return "Open-Meteo returned HTTP \(code)."
        case .network(let error):
            return "Could not reach Open-Meteo: \(error.localizedDescription)"
        case .malformedResponse:
            return "Open-Meteo returned an unexpected response shape."
        }
    }
}

/// Open-Meteo Air Quality API (https://open-meteo.com/en/docs/air-quality-api)
/// — free, no API key, global coverage. Mirrors ios/'s AirQualityClient,
/// trimmed to fetchCurrent() only: this app has no history-chart or
/// forecast screen, so fetchHistory()/fetchForecast() have no caller here
/// (see watchos/README.md).
actor AirQualityClient {
    /// Open-Meteo air-quality API base URL used by every request in this client.
    private let host = "https://air-quality-api.open-meteo.com/v1/air-quality"
    /// The URLSession used to perform requests — real callers use `.shared`;
    /// tests inject a session backed by a stub `URLProtocol`.
    private let urlSession: URLSession

    /// `urlSession` defaults to `.shared` for every real caller; tests
    /// inject a session backed by a stub `URLProtocol` so the request-
    /// building/response-parsing code below can be exercised offline.
    ///
    /// - Parameter urlSession: Session to perform requests on. Defaults to `.shared`.
    init(urlSession: URLSession = .shared) {
        self.urlSession = urlSession
    }

    /// Fetches the current AQI/PM reading for a coordinate.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    /// - Returns: The current air-quality reading.
    /// - Throws: `AirQualityError` on any request/response failure.
    func fetchCurrent(latitude: Double, longitude: Double) async throws -> AirQualityReading {
        let data = try await fetch(query: [
            "latitude": String(latitude),
            "longitude": String(longitude),
            "current": "us_aqi,pm2_5,pm10",
        ])

        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let current = root["current"] as? [String: Any],
            let aqi = current["us_aqi"] as? Int,
            let timeString = current["time"] as? String,
            let time = Self.parseOpenMeteoTime(timeString)
        else {
            throw AirQualityError.malformedResponse
        }

        return AirQualityReading(
            aqi: aqi,
            pm2_5: current["pm2_5"] as? Double,
            pm10: current["pm10"] as? Double,
            time: time
        )
    }

    /// Open-Meteo returns naive "YYYY-MM-DDTHH:mm" wall-clock strings in the
    /// requested timezone (we always request UTC) — no seconds, no offset —
    /// so append both before handing to ISO8601DateFormatter.
    ///
    /// - Parameter string: Open-Meteo's naive hourly timestamp string.
    /// - Returns: The parsed `Date`, or nil if `string` couldn't be parsed.
    private static func parseOpenMeteoTime(_ string: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: string + ":00Z")
    }

    /// Builds and sends a GET request against the Open-Meteo air-quality API.
    ///
    /// - Parameter query: Query parameters to send.
    /// - Returns: The raw response body.
    /// - Throws: `CancellationError` if the request was cancelled,
    ///   `AirQualityError.network` for any other transport failure,
    ///   `AirQualityError.malformedResponse` if the response isn't HTTP,
    ///   `AirQualityError.http` for a non-200 status.
    private func fetch(query: [String: String]) async throws -> Data {
        var components = URLComponents(string: host)!
        components.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }

        var request = URLRequest(url: components.url!)
        request.setValue("application/json", forHTTPHeaderField: "Accept")

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await urlSession.data(for: request)
        } catch let urlError as URLError where urlError.code == .cancelled {
            // See SenseCAPClient.send()'s matching catch — a superseded
            // request isn't a real failure, so rethrow Swift's own
            // cancellation signal instead of wrapping in .network.
            throw CancellationError()
        } catch {
            throw AirQualityError.network(error)
        }

        guard let http = response as? HTTPURLResponse else {
            throw AirQualityError.malformedResponse
        }
        guard http.statusCode == 200 else {
            throw AirQualityError.http(http.statusCode)
        }
        return data
    }
}
