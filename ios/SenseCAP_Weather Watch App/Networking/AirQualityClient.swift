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
            return String(localized: "Open-Meteo returned HTTP \(code).")
        case .network(let error):
            return String(localized: "Could not reach Open-Meteo: \(error.localizedDescription)")
        case .malformedResponse:
            return String(localized: "Open-Meteo returned an unexpected response shape.")
        }
    }
}

/// Open-Meteo Air Quality API (https://open-meteo.com/en/docs/air-quality-api)
/// — free, no API key, global coverage. Mirrors ios/'s AirQualityClient,
/// trimmed to fetchCurrent() plus fetchLast24hAQIRange() (the Air Quality
/// row's 24-hour low/high): this app has no history-chart or forecast
/// screen, so fetchHistory()/fetchForecast() have no caller here (see
/// README.md).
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

    /// The lowest and highest hourly US AQI over the last 24 hours, for the
    /// Air Quality row's low/high line — the same values ios/'s
    /// `fetchHistory(latitude:longitude:range: .day)` would chart.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    /// - Returns: The 24-hour AQI range, or nil if Open-Meteo had no hourly
    ///   values in that window.
    /// - Throws: `AirQualityError` on any request/response failure.
    func fetchLast24hAQIRange(latitude: Double, longitude: Double) async throws -> ValueRange? {
        let data = try await fetch(query: [
            "latitude": String(latitude),
            "longitude": String(longitude),
            "hourly": "us_aqi",
            "past_days": "1",
            "forecast_days": "1", // ensures "today" is covered; trimmed to `now` below
            "timezone": "UTC",
        ])
        let now = Date()
        return try Self.parseHourlyAQIRange(from: data, start: now.addingTimeInterval(-24 * 3600), end: now)
    }

    /// Parses an Open-Meteo `hourly=us_aqi` response into the range of its
    /// values between `start` and `end` (inclusive). Split out of
    /// `fetchLast24hAQIRange(latitude:longitude:)` so it can be unit-tested
    /// directly against crafted JSON.
    ///
    /// - Parameters:
    ///   - data: The raw response body (`hourly.time` / `hourly.us_aqi`
    ///     arrays, aligned by index; a null AQI entry is skipped).
    ///   - start: Earliest hour to include.
    ///   - end: Latest hour to include; `>= start`.
    /// - Returns: The range of in-window AQI values, or nil if there are none.
    /// - Throws: `AirQualityError.malformedResponse` if the hourly arrays
    ///   are missing.
    static func parseHourlyAQIRange(from data: Data, start: Date, end: Date) throws -> ValueRange? {
        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let hourly = root["hourly"] as? [String: Any],
            let times = hourly["time"] as? [String],
            let values = hourly["us_aqi"] as? [Any]
        else {
            throw AirQualityError.malformedResponse
        }
        var inWindow: [Double] = []
        for (timeString, rawValue) in zip(times, values) {
            guard
                let value = (rawValue as? NSNumber)?.doubleValue,
                let date = parseOpenMeteoTime(timeString),
                date >= start, date <= end
            else { continue }
            inWindow.append(value)
        }
        return ValueRange(of: inWindow)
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
