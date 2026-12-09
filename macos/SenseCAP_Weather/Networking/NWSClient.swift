import Foundation

/// Failure modes `NWSClient`'s methods can throw.
enum NWSError: LocalizedError {
    /// NWS responded with a non-200 HTTP status; carries the status code.
    case http(Int)
    /// The request couldn't be completed at all (network-level failure).
    case network(Error)
    /// The response wasn't shaped the way this client expects.
    case malformedResponse
    /// NWS's /points response had no forecast URLs for the requested
    /// coordinate (typically: the location is outside NWS's US-only coverage).
    case noForecastForLocation

    var errorDescription: String? {
        switch self {
        case .http(let code):
            return String(localized: "National Weather Service returned HTTP \(code).")
        case .network(let error):
            return String(localized: "Could not reach the National Weather Service: \(error.localizedDescription)")
        case .malformedResponse:
            return String(localized: "National Weather Service returned an unexpected response shape.")
        case .noForecastForLocation:
            return String(localized: "National Weather Service did not return forecast URLs for this location.")
        }
    }
}

/// National Weather Service (api.weather.gov) forecast — mirrors
/// apache/cgi-bin/_forecast.py. Free, no API key, **US-only** — callers
/// don't use this directly; ForecastService wraps it with an
/// OpenMeteoForecastClient fallback for locations (or NWS outages) this
/// can't serve. ForecastView sources coordinates from the station's own
/// SenseCAP position (see DevicePosition); LocalForecastView sources them
/// from the device's own location instead (see LocationProvider) — this
/// client itself is agnostic to which.
actor NWSClient {
    /// Base URL for every National Weather Service API call in this client.
    private let host = "https://api.weather.gov"
    // NWS asks API consumers to identify themselves; mirrors _forecast.py's USER_AGENT.
    /// Identifies this app to NWS in every request's User-Agent header.
    private let userAgent = "SenseCAP_WeatherApp-macOS/1.0 (self-hosted personal weather dashboard)"
    /// The URLSession used to perform requests — real callers use `.shared`;
    /// tests inject a session backed by a stub `URLProtocol`.
    private let urlSession: URLSession

    // Instance property, not static — ISO8601DateFormatter isn't Sendable,
    // so under Swift 6 strict concurrency it needs to live inside this
    // actor's own isolation rather than as shared static state.
    /// Parses NWS's ISO-8601 period start-time strings.
    private let isoFormatter: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter
    }()

    /// `urlSession` defaults to `.shared` for every real caller; tests
    /// inject a session backed by a stub `URLProtocol` so the request-
    /// building/response-parsing code below can be exercised offline.
    ///
    /// - Parameter urlSession: Session to perform requests on. Defaults to `.shared`.
    init(urlSession: URLSession = .shared) {
        self.urlSession = urlSession
    }

    /// Fetches the next `hours` hourly forecast periods for a coordinate.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    ///   - hours: How many upcoming hourly periods to return. Defaults to 24.
    /// - Returns: Up to `hours` hourly forecast periods, in chronological order.
    /// - Throws: `NWSError` on any request/response failure, including
    ///   `.noForecastForLocation` for out-of-coverage coordinates.
    func fetchHourly(latitude: Double, longitude: Double, hours: Int = 24) async throws -> [HourlyForecastPeriod] {
        let urls = try await gridURLs(latitude: latitude, longitude: longitude)
        let periods = try await periods(at: urls.hourly)

        return periods.prefix(hours).compactMap { period -> HourlyForecastPeriod? in
            guard
                let startTime = period["startTime"] as? String,
                let time = isoFormatter.date(from: startTime)
            else { return nil }
            let isDaytime = period["isDaytime"] as? Bool ?? true
            let shortForecast = period["shortForecast"] as? String ?? ""
            let pop = (period["probabilityOfPrecipitation"] as? [String: Any])?["value"] as? NSNumber

            return HourlyForecastPeriod(
                time: time,
                temperature: (period["temperature"] as? NSNumber)?.intValue,
                unit: period["temperatureUnit"] as? String ?? "F",
                iconKey: WeatherIconKey.forCondition(shortForecast, isDaytime: isDaytime),
                shortForecast: shortForecast,
                pop: pop?.intValue,
                windSpeed: period["windSpeed"] as? String,
                windDirection: period["windDirection"] as? String,
                windGust: period["windGust"] as? String
            )
        }
    }

    /// Fetches the next `days` calendar days of daily (high/low) forecast
    /// for a coordinate, pairing NWS's day/night periods.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    ///   - days: How many upcoming calendar dates to return. Defaults to 7.
    /// - Returns: Up to `days` daily forecast entries, in chronological order.
    /// - Throws: `NWSError` on any request/response failure, including
    ///   `.noForecastForLocation` for out-of-coverage coordinates.
    func fetchDaily(latitude: Double, longitude: Double, days: Int = 7) async throws -> [DailyForecastPeriod] {
        let urls = try await gridURLs(latitude: latitude, longitude: longitude)
        let periods = try await periods(at: urls.forecast)

        /// Accumulates one calendar date's day/night period data as it's
        /// walked below, before being converted to a `DailyForecastPeriod`.
        struct Bucket {
            /// Anchor timestamp for this calendar date (the day period's
            /// start time, or the night period's if no day period exists yet).
            var date: Date
            /// High temperature from the day period, if seen yet.
            var high: Int?
            /// Low temperature from the night period, if seen yet.
            var low: Int?
            /// Temperature unit for `high`/`low`.
            var unit = "F"
            /// Icon key for this date, from whichever period set it first.
            var iconKey: WeatherIconKey?
            /// Condition summary for this date, from whichever period set it first.
            var shortForecast = ""
            /// Sustained wind speed, from whichever period set it first (same priority as iconKey).
            var windSpeed: String?
            /// Wind direction, from whichever period set it first (same priority as iconKey).
            var windDirection: String?
            /// Peak wind gust, from whichever period set it first (same priority as iconKey).
            var windGust: String?
        }

        var buckets: [String: Bucket] = [:]
        var order: [String] = []

        for period in periods {
            guard
                let startTime = period["startTime"] as? String,
                let time = isoFormatter.date(from: startTime)
            else { continue }
            // NWS's startTime carries its own UTC offset, which for a fixed
            // station is effectively already local time — the leading 10
            // characters (YYYY-MM-DD) group periods by calendar date the
            // same way date_key = start[:10] does in _forecast.py.
            let dateKey = String(startTime.prefix(10))
            let isDaytime = period["isDaytime"] as? Bool ?? true
            let shortForecast = period["shortForecast"] as? String ?? ""
            let temperature = (period["temperature"] as? NSNumber)?.intValue
            let unit = period["temperatureUnit"] as? String ?? "F"

            if buckets[dateKey] == nil {
                buckets[dateKey] = Bucket(date: time)
                order.append(dateKey)
            }

            let windSpeed = period["windSpeed"] as? String
            let windDirection = period["windDirection"] as? String
            let windGust = period["windGust"] as? String

            if isDaytime {
                buckets[dateKey]?.high = temperature
                buckets[dateKey]?.unit = unit
                buckets[dateKey]?.iconKey = WeatherIconKey.forCondition(shortForecast, isDaytime: true)
                buckets[dateKey]?.shortForecast = shortForecast
                buckets[dateKey]?.windSpeed = windSpeed
                buckets[dateKey]?.windDirection = windDirection
                buckets[dateKey]?.windGust = windGust
            } else {
                buckets[dateKey]?.low = temperature
                // Only night data so far (e.g. "Tonight" as the first period).
                if buckets[dateKey]?.iconKey == nil {
                    buckets[dateKey]?.unit = unit
                    buckets[dateKey]?.iconKey = WeatherIconKey.forCondition(shortForecast, isDaytime: false)
                    buckets[dateKey]?.shortForecast = shortForecast
                    buckets[dateKey]?.windSpeed = windSpeed
                    buckets[dateKey]?.windDirection = windDirection
                    buckets[dateKey]?.windGust = windGust
                }
            }
        }

        return order.prefix(days).compactMap { key in
            guard let bucket = buckets[key] else { return nil }
            return DailyForecastPeriod(
                date: bucket.date,
                high: bucket.high,
                low: bucket.low,
                unit: bucket.unit,
                iconKey: bucket.iconKey ?? .sun,
                shortForecast: bucket.shortForecast,
                windSpeed: bucket.windSpeed,
                windDirection: bucket.windDirection,
                windGust: bucket.windGust
            )
        }
    }

    /// Fetches and extracts the `properties.periods` array from one NWS
    /// forecast-grid URL.
    ///
    /// - Parameter url: The forecast or forecastHourly URL to fetch.
    /// - Returns: The raw period dictionaries.
    /// - Throws: `NWSError.malformedResponse` if the expected fields are missing.
    private func periods(at url: URL) async throws -> [[String: Any]] {
        let data = try await fetchJSON(url)
        guard
            let properties = data["properties"] as? [String: Any],
            let periods = properties["periods"] as? [[String: Any]]
        else {
            throw NWSError.malformedResponse
        }
        return periods
    }

    /// NWS forecasts are served per grid cell, not raw lat/lon — /points maps
    /// a coordinate to its office + grid forecast URLs. Called fresh each
    /// time (once per fetchHourly/fetchDaily call), same as _grid_urls() in
    /// _forecast.py — neither side caches it.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    /// - Returns: The daily (`forecast`) and hourly (`hourly`) grid URLs for
    ///   this coordinate's grid cell.
    /// - Throws: `NWSError.noForecastForLocation` if either URL is missing
    ///   (out-of-coverage coordinate), `NWSError.malformedResponse` if the
    ///   /points URL itself is invalid.
    private func gridURLs(latitude: Double, longitude: Double) async throws -> (forecast: URL, hourly: URL) {
        guard let pointsURL = URL(string: "\(host)/points/\(latitude),\(longitude)") else {
            throw NWSError.malformedResponse
        }
        let data = try await fetchJSON(pointsURL)
        guard
            let properties = data["properties"] as? [String: Any],
            let forecastString = properties["forecast"] as? String,
            let hourlyString = properties["forecastHourly"] as? String,
            let forecastURL = URL(string: forecastString),
            let hourlyURL = URL(string: hourlyString)
        else {
            throw NWSError.noForecastForLocation
        }
        return (forecastURL, hourlyURL)
    }

    /// GETs one NWS URL and parses its JSON response body.
    ///
    /// - Parameter url: The URL to fetch.
    /// - Returns: The parsed top-level JSON object.
    /// - Throws: `CancellationError` if the request was cancelled,
    ///   `NWSError.network` for any other transport failure,
    ///   `NWSError.malformedResponse` if the response isn't HTTP or isn't
    ///   parseable JSON, `NWSError.http` for a non-200 status.
    private func fetchJSON(_ url: URL) async throws -> [String: Any] {
        var request = URLRequest(url: url)
        request.setValue(userAgent, forHTTPHeaderField: "User-Agent")
        request.setValue("application/geo+json", forHTTPHeaderField: "Accept")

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
            throw NWSError.network(error)
        }

        guard let http = response as? HTTPURLResponse else {
            throw NWSError.malformedResponse
        }
        guard http.statusCode == 200 else {
            throw NWSError.http(http.statusCode)
        }
        guard let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw NWSError.malformedResponse
        }
        return json
    }
}
