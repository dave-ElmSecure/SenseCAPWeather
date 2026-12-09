import Foundation

/// Failure modes `OpenMeteoForecastClient`'s methods can throw.
enum OpenMeteoForecastError: LocalizedError {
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

/// Global forecast fallback for NWSClient, which only covers the US (see
/// its own doc comment) — ForecastService falls back to this whenever NWS
/// can't serve a location. Open-Meteo's forecast API
/// (https://open-meteo.com/en/docs) is free, no API key, global coverage —
/// same source AirQualityClient already talks to, just the weather-forecast
/// endpoint instead of the air-quality one. Builds the same
/// HourlyForecastPeriod/DailyForecastPeriod models NWSClient does (via
/// WeatherIconKey.forWMOCode(_:isDaytime:) in Forecast.swift, translating
/// Open-Meteo's numeric WMO weather codes instead of NWS's free-text
/// shortForecast), so ForecastView/LocalForecastView and their card views
/// don't need to know which source produced them.
actor OpenMeteoForecastClient {
    /// Open-Meteo forecast API base URL used by every request in this client.
    private let host = "https://api.open-meteo.com/v1/forecast"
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

    /// Fetches the next `hours` hourly forecast periods for a coordinate.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    ///   - hours: How many upcoming hourly periods to return. Defaults to 24.
    /// - Returns: Up to `hours` hourly forecast periods, in chronological order.
    /// - Throws: `OpenMeteoForecastError` on any request/response failure.
    func fetchHourly(latitude: Double, longitude: Double, hours: Int = 24) async throws -> [HourlyForecastPeriod] {
        let data = try await fetch(query: [
            "latitude": String(latitude),
            "longitude": String(longitude),
            "hourly": "temperature_2m,precipitation_probability,weather_code,is_day,wind_speed_10m,wind_gusts_10m,wind_direction_10m",
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "forecast_days": "7",
            "timezone": "UTC",
        ])

        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let hourly = root["hourly"] as? [String: Any],
            let times = hourly["time"] as? [String],
            let temperatures = hourly["temperature_2m"] as? [Any],
            let codes = hourly["weather_code"] as? [Any],
            let isDayFlags = hourly["is_day"] as? [Any]
        else {
            throw OpenMeteoForecastError.malformedResponse
        }
        let pops = hourly["precipitation_probability"] as? [Any]
        let windSpeeds = hourly["wind_speed_10m"] as? [Any]
        let windGusts = hourly["wind_gusts_10m"] as? [Any]
        let windDirections = hourly["wind_direction_10m"] as? [Any]

        let periods: [HourlyForecastPeriod] = times.indices.compactMap { index in
            guard let time = Self.parseOpenMeteoTime(times[index]) else { return nil }
            let code = (codes[safe: index] as? NSNumber)?.intValue ?? 0
            let isDaytime = ((isDayFlags[safe: index] as? NSNumber)?.intValue ?? 1) == 1
            let windSpeed = (windSpeeds?[safe: index] as? NSNumber)?.doubleValue
            let windGust = (windGusts?[safe: index] as? NSNumber)?.doubleValue

            return HourlyForecastPeriod(
                time: time,
                temperature: (temperatures[safe: index] as? NSNumber)?.intValue,
                unit: "F",
                iconKey: WeatherIconKey.forWMOCode(code, isDaytime: isDaytime),
                shortForecast: Self.shortForecast(forWMOCode: code),
                pop: (pops?[safe: index] as? NSNumber)?.intValue,
                windSpeed: Self.windText(windSpeed),
                windDirection: (windDirections?[safe: index] as? NSNumber).map { MeasurementInfo.compassLabel(forDegrees: $0.doubleValue) },
                windGust: Self.gustText(windGust, sustained: windSpeed)
            )
        }
        return Array(periods.prefix(hours))
    }

    /// Fetches the next `days` calendar days of daily (high/low) forecast for a coordinate.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    ///   - days: How many upcoming calendar dates to return. Defaults to 7.
    /// - Returns: Up to `days` daily forecast entries, in chronological order.
    /// - Throws: `OpenMeteoForecastError` on any request/response failure.
    func fetchDaily(latitude: Double, longitude: Double, days: Int = 7) async throws -> [DailyForecastPeriod] {
        let data = try await fetch(query: [
            "latitude": String(latitude),
            "longitude": String(longitude),
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,wind_speed_10m_max,wind_gusts_10m_max,wind_direction_10m_dominant",
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "forecast_days": "7",
            "timezone": "UTC",
        ])

        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let daily = root["daily"] as? [String: Any],
            let times = daily["time"] as? [String],
            let highs = daily["temperature_2m_max"] as? [Any],
            let lows = daily["temperature_2m_min"] as? [Any],
            let codes = daily["weather_code"] as? [Any]
        else {
            throw OpenMeteoForecastError.malformedResponse
        }
        let windSpeeds = daily["wind_speed_10m_max"] as? [Any]
        let windGusts = daily["wind_gusts_10m_max"] as? [Any]
        let windDirections = daily["wind_direction_10m_dominant"] as? [Any]

        let periods: [DailyForecastPeriod] = times.indices.compactMap { index in
            // Daily "time" values are bare dates ("2026-08-18"), not
            // date-times — parseOpenMeteoDate anchors them to noon UTC so
            // they land safely inside the right calendar day regardless of
            // the device's own timezone offset.
            guard let date = Self.parseOpenMeteoDate(times[index]) else { return nil }
            let code = (codes[safe: index] as? NSNumber)?.intValue ?? 0
            let windSpeed = (windSpeeds?[safe: index] as? NSNumber)?.doubleValue
            let windGust = (windGusts?[safe: index] as? NSNumber)?.doubleValue

            return DailyForecastPeriod(
                date: date,
                high: (highs[safe: index] as? NSNumber)?.intValue,
                low: (lows[safe: index] as? NSNumber)?.intValue,
                unit: "F",
                iconKey: WeatherIconKey.forWMOCode(code, isDaytime: true),
                shortForecast: Self.shortForecast(forWMOCode: code),
                windSpeed: Self.windText(windSpeed),
                windDirection: (windDirections?[safe: index] as? NSNumber).map { MeasurementInfo.compassLabel(forDegrees: $0.doubleValue) },
                windGust: Self.gustText(windGust, sustained: windSpeed)
            )
        }
        return Array(periods.prefix(days))
    }

    /// Open-Meteo returns naive "YYYY-MM-DDTHH:mm" wall-clock strings in the
    /// requested timezone (we always request UTC) — no seconds, no offset —
    /// so append both before handing to ISO8601DateFormatter. Same approach
    /// as AirQualityClient.parseOpenMeteoTime().
    ///
    /// - Parameter string: Open-Meteo's naive hourly timestamp string.
    /// - Returns: The parsed `Date`, or nil if `string` couldn't be parsed.
    private static func parseOpenMeteoTime(_ string: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: string + ":00Z")
    }

    /// Daily values are bare "YYYY-MM-DD" dates, one level coarser than the
    /// hourly timestamps above — anchor to noon UTC rather than midnight so
    /// the resulting Date can't drift into the adjacent calendar day once
    /// interpreted in the device's own timezone.
    ///
    /// - Parameter string: Open-Meteo's bare daily date string.
    /// - Returns: The parsed `Date`, anchored to noon UTC, or nil if
    ///   `string` couldn't be parsed.
    private static func parseOpenMeteoDate(_ string: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: string + "T12:00:00Z")
    }

    /// Open-Meteo has no free-text equivalent of NWS's shortForecast — just
    /// numeric WMO weather codes — so this is the closest match to what a
    /// card's caption line shows on the NWS-backed path.
    ///
    /// - Parameter code: The WMO weather interpretation code reported by Open-Meteo.
    /// - Returns: A short human-readable condition summary, in the user's
    ///   language (the icon comes from the code itself, not this text).
    private static func shortForecast(forWMOCode code: Int) -> String {
        switch code {
        case 0: return String(localized: "Clear", comment: "Forecast condition")
        case 1: return String(localized: "Mainly Clear", comment: "Forecast condition")
        case 2: return String(localized: "Partly Cloudy", comment: "Forecast condition")
        case 3: return String(localized: "Overcast", comment: "Forecast condition")
        case 45, 48: return String(localized: "Fog", comment: "Forecast condition")
        case 51, 53, 55: return String(localized: "Drizzle", comment: "Forecast condition")
        case 56, 57: return String(localized: "Freezing Drizzle", comment: "Forecast condition")
        case 61, 63, 65: return String(localized: "Rain", comment: "Forecast condition")
        case 66, 67: return String(localized: "Freezing Rain", comment: "Forecast condition")
        case 71, 73, 75: return String(localized: "Snow", comment: "Forecast condition")
        case 77: return String(localized: "Snow Grains", comment: "Forecast condition")
        case 80, 81, 82: return String(localized: "Rain Showers", comment: "Forecast condition")
        case 85, 86: return String(localized: "Snow Showers", comment: "Forecast condition")
        case 95: return String(localized: "Thunderstorm", comment: "Forecast condition")
        case 96, 99: return String(localized: "Thunderstorm, Hail", comment: "Forecast condition")
        default: return String(localized: "Mixed", comment: "Forecast condition")
        }
    }

    /// Formats a wind speed (already fetched in mph, via `wind_speed_unit=mph`)
    /// as free text matching NWSClient's own format (e.g. "10 mph"), so
    /// ForecastCards.swift's rendering doesn't need to know which source
    /// produced a period.
    ///
    /// - Parameter mph: Wind speed in miles per hour, or nil if not reported.
    /// - Returns: "<rounded> mph", or nil if `mph` is nil.
    private static func windText(_ mph: Double?) -> String? {
        guard let mph else { return nil }
        return "\(Int(mph.rounded())) mph"
    }

    /// Formats a wind gust as free text, but only when it's notably higher
    /// than the sustained speed — Open-Meteo always reports a gust value,
    /// even a calm one equal to the sustained speed, unlike NWS's own
    /// windGust field (which is only present for a genuinely gusty period).
    /// A 10 mph margin approximates that same "notably gustier" threshold.
    ///
    /// - Parameters:
    ///   - mph: Gust speed in miles per hour, or nil if not reported.
    ///   - sustained: This period's sustained wind speed in miles per hour,
    ///     for comparison.
    /// - Returns: "<rounded> mph", or nil if `mph`/`sustained` is nil or the
    ///   gust isn't at least 10 mph above the sustained speed.
    private static func gustText(_ mph: Double?, sustained: Double?) -> String? {
        guard let mph, let sustained, mph >= sustained + 10 else { return nil }
        return "\(Int(mph.rounded())) mph"
    }

    /// Builds and sends a GET request against the Open-Meteo forecast API.
    ///
    /// - Parameter query: Query parameters to send.
    /// - Returns: The raw response body.
    /// - Throws: `CancellationError` if the request was cancelled,
    ///   `OpenMeteoForecastError.network` for any other transport failure,
    ///   `OpenMeteoForecastError.malformedResponse` if the response isn't
    ///   HTTP, `OpenMeteoForecastError.http` for a non-200 status.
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
            throw OpenMeteoForecastError.network(error)
        }

        guard let http = response as? HTTPURLResponse else {
            throw OpenMeteoForecastError.malformedResponse
        }
        guard http.statusCode == 200 else {
            throw OpenMeteoForecastError.http(http.statusCode)
        }
        return data
    }
}

private extension Array {
    /// Defensive against Open-Meteo's parallel-array response ever coming
    /// back with mismatched lengths between fields — same spirit as the
    /// compactMap/guard-let patterns NWSClient and AirQualityClient already
    /// use rather than force-unwrapping parsed JSON.
    ///
    /// - Parameter index: The index to look up.
    /// - Returns: The element at `index`, or nil if it's out of bounds.
    subscript(safe index: Int) -> Element? {
        indices.contains(index) ? self[index] : nil
    }
}
