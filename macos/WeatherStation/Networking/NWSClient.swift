import Foundation

enum NWSError: LocalizedError {
    case http(Int)
    case network(Error)
    case malformedResponse
    case noForecastForLocation

    var errorDescription: String? {
        switch self {
        case .http(let code):
            return "National Weather Service returned HTTP \(code)."
        case .network(let error):
            return "Could not reach the National Weather Service: \(error.localizedDescription)"
        case .malformedResponse:
            return "National Weather Service returned an unexpected response shape."
        case .noForecastForLocation:
            return "National Weather Service did not return forecast URLs for this location."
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
    private let host = "https://api.weather.gov"
    // NWS asks API consumers to identify themselves; mirrors _forecast.py's USER_AGENT.
    private let userAgent = "WeatherStationApp-macOS/1.0 (self-hosted personal weather dashboard)"
    private let urlSession: URLSession

    // Instance property, not static — ISO8601DateFormatter isn't Sendable,
    // so under Swift 6 strict concurrency it needs to live inside this
    // actor's own isolation rather than as shared static state.
    private let isoFormatter: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter
    }()

    /// `urlSession` defaults to `.shared` for every real caller; tests
    /// inject a session backed by a stub `URLProtocol` so the request-
    /// building/response-parsing code below can be exercised offline.
    init(urlSession: URLSession = .shared) {
        self.urlSession = urlSession
    }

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
                pop: pop?.intValue
            )
        }
    }

    func fetchDaily(latitude: Double, longitude: Double, days: Int = 7) async throws -> [DailyForecastPeriod] {
        let urls = try await gridURLs(latitude: latitude, longitude: longitude)
        let periods = try await periods(at: urls.forecast)

        struct Bucket {
            var date: Date
            var high: Int?
            var low: Int?
            var unit = "F"
            var iconKey: WeatherIconKey?
            var shortForecast = ""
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

            if isDaytime {
                buckets[dateKey]?.high = temperature
                buckets[dateKey]?.unit = unit
                buckets[dateKey]?.iconKey = WeatherIconKey.forCondition(shortForecast, isDaytime: true)
                buckets[dateKey]?.shortForecast = shortForecast
            } else {
                buckets[dateKey]?.low = temperature
                // Only night data so far (e.g. "Tonight" as the first period).
                if buckets[dateKey]?.iconKey == nil {
                    buckets[dateKey]?.unit = unit
                    buckets[dateKey]?.iconKey = WeatherIconKey.forCondition(shortForecast, isDaytime: false)
                    buckets[dateKey]?.shortForecast = shortForecast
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
                shortForecast: bucket.shortForecast
            )
        }
    }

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
