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
/// — free, no API key, global coverage. Mirrors apache/cgi-bin/_air_quality.py:
/// SenseCAP has no air-quality sensor data, so (like that Python module) this
/// talks to an external, location-based source directly instead.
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

    /// range -> (span, `past_days` to request). past_days is padded a day
    /// beyond the span so the [now - span, now] window is always fully
    /// covered regardless of Open-Meteo's own day-boundary bucketing;
    /// results are trimmed to the exact window client-side. Same values as
    /// HISTORY_RANGES in _air_quality.py.
    ///
    /// - Parameter range: The preset lookback window to translate.
    /// - Returns: The span (seconds) and `past_days` parameter to request.
    private func historyWindow(for range: HistoryRange) -> (span: TimeInterval, pastDays: Int) {
        switch range {
        case .day: return (24 * 3600, 2)
        case .week: return (7 * 24 * 3600, 8)
        case .month: return (30 * 24 * 3600, 31)
        }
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

    /// AQI figures for use alongside the NWS forecast on ForecastView —
    /// mirrors get_air_quality_forecast() in _air_quality.py. Deliberately
    /// uncached, same as the Apache side (a multi-point forecast has no
    /// single "the data" timestamp to key a cache entry's freshness off of).
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    ///   - timeZone: Timezone used to bucket the daily-max values by local
    ///     calendar date. Defaults to the device's current timezone.
    /// - Returns: Hourly and daily-max AQI figures for the next 7 days
    ///   (Open-Meteo's own AQI forecast horizon may cover fewer).
    /// - Throws: `AirQualityError` on any request/response failure.
    func fetchForecast(latitude: Double, longitude: Double, timeZone: TimeZone = .current) async throws -> AQIForecast {
        let data = try await fetch(query: [
            "latitude": String(latitude),
            "longitude": String(longitude),
            "hourly": "us_aqi",
            "forecast_days": "7",
            "timezone": "UTC",
        ])

        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let hourly = root["hourly"] as? [String: Any],
            let times = hourly["time"] as? [String],
            let values = hourly["us_aqi"] as? [Any]
        else {
            throw AirQualityError.malformedResponse
        }

        var hourlyByEpoch: [Int64: Int] = [:]
        var dailyMax: [String: Int] = [:]
        for (timeString, rawValue) in zip(times, values) {
            guard
                let value = (rawValue as? NSNumber)?.intValue,
                let date = Self.parseOpenMeteoTime(timeString)
            else { continue }
            let epochMs = Int64((date.timeIntervalSince1970 * 1000).rounded())
            hourlyByEpoch[epochMs] = value
            let dateKey = AQIForecast.dateKey(for: date, timeZone: timeZone)
            dailyMax[dateKey] = max(dailyMax[dateKey] ?? value, value)
        }

        return AQIForecast(hourly: hourlyByEpoch, daily: dailyMax)
    }

    /// Fetches a preset-range AQI history series for a coordinate.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    ///   - range: Preset lookback window to fetch.
    /// - Returns: AQI history points, ascending by time, trimmed to exactly
    ///   the requested window.
    /// - Throws: `AirQualityError` on any request/response failure.
    func fetchHistory(latitude: Double, longitude: Double, range: HistoryRange) async throws -> [HistoryPoint] {
        let window = historyWindow(for: range)
        let data = try await fetch(query: [
            "latitude": String(latitude),
            "longitude": String(longitude),
            "hourly": "us_aqi",
            "past_days": String(window.pastDays),
            "forecast_days": "1", // ensures "today" is covered; trimmed to `now` below anyway
            "timezone": "UTC",
        ])

        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let hourly = root["hourly"] as? [String: Any],
            let times = hourly["time"] as? [String],
            let values = hourly["us_aqi"] as? [Any]
        else {
            throw AirQualityError.malformedResponse
        }

        let now = Date()
        let start = now.addingTimeInterval(-window.span)

        var points: [HistoryPoint] = []
        for (timeString, rawValue) in zip(times, values) {
            guard
                let value = (rawValue as? NSNumber)?.doubleValue,
                let date = Self.parseOpenMeteoTime(timeString),
                date >= start, date <= now
            else { continue }
            points.append(HistoryPoint(date: date, value: value))
        }
        points.sort { $0.date < $1.date }
        return points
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
