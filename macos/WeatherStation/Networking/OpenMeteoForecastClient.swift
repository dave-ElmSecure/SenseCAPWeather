import Foundation

enum OpenMeteoForecastError: LocalizedError {
    case http(Int)
    case network(Error)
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
    private let host = "https://api.open-meteo.com/v1/forecast"
    private let urlSession: URLSession

    /// `urlSession` defaults to `.shared` for every real caller; tests
    /// inject a session backed by a stub `URLProtocol` so the request-
    /// building/response-parsing code below can be exercised offline.
    init(urlSession: URLSession = .shared) {
        self.urlSession = urlSession
    }

    func fetchHourly(latitude: Double, longitude: Double, hours: Int = 24) async throws -> [HourlyForecastPeriod] {
        let data = try await fetch(query: [
            "latitude": String(latitude),
            "longitude": String(longitude),
            "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
            "temperature_unit": "fahrenheit",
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

        let periods: [HourlyForecastPeriod] = times.indices.compactMap { index in
            guard let time = Self.parseOpenMeteoTime(times[index]) else { return nil }
            let code = (codes[safe: index] as? NSNumber)?.intValue ?? 0
            let isDaytime = ((isDayFlags[safe: index] as? NSNumber)?.intValue ?? 1) == 1

            return HourlyForecastPeriod(
                time: time,
                temperature: (temperatures[safe: index] as? NSNumber)?.intValue,
                unit: "F",
                iconKey: WeatherIconKey.forWMOCode(code, isDaytime: isDaytime),
                shortForecast: Self.shortForecast(forWMOCode: code),
                pop: (pops?[safe: index] as? NSNumber)?.intValue
            )
        }
        return Array(periods.prefix(hours))
    }

    func fetchDaily(latitude: Double, longitude: Double, days: Int = 7) async throws -> [DailyForecastPeriod] {
        let data = try await fetch(query: [
            "latitude": String(latitude),
            "longitude": String(longitude),
            "daily": "weather_code,temperature_2m_max,temperature_2m_min",
            "temperature_unit": "fahrenheit",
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

        let periods: [DailyForecastPeriod] = times.indices.compactMap { index in
            // Daily "time" values are bare dates ("2026-08-18"), not
            // date-times — parseOpenMeteoDate anchors them to noon UTC so
            // they land safely inside the right calendar day regardless of
            // the device's own timezone offset.
            guard let date = Self.parseOpenMeteoDate(times[index]) else { return nil }
            let code = (codes[safe: index] as? NSNumber)?.intValue ?? 0

            return DailyForecastPeriod(
                date: date,
                high: (highs[safe: index] as? NSNumber)?.intValue,
                low: (lows[safe: index] as? NSNumber)?.intValue,
                unit: "F",
                iconKey: WeatherIconKey.forWMOCode(code, isDaytime: true),
                shortForecast: Self.shortForecast(forWMOCode: code)
            )
        }
        return Array(periods.prefix(days))
    }

    /// Open-Meteo returns naive "YYYY-MM-DDTHH:mm" wall-clock strings in the
    /// requested timezone (we always request UTC) — no seconds, no offset —
    /// so append both before handing to ISO8601DateFormatter. Same approach
    /// as AirQualityClient.parseOpenMeteoTime().
    private static func parseOpenMeteoTime(_ string: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: string + ":00Z")
    }

    /// Daily values are bare "YYYY-MM-DD" dates, one level coarser than the
    /// hourly timestamps above — anchor to noon UTC rather than midnight so
    /// the resulting Date can't drift into the adjacent calendar day once
    /// interpreted in the device's own timezone.
    private static func parseOpenMeteoDate(_ string: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: string + "T12:00:00Z")
    }

    /// Open-Meteo has no free-text equivalent of NWS's shortForecast — just
    /// numeric WMO weather codes — so this is the closest match to what a
    /// card's caption line shows on the NWS-backed path.
    private static func shortForecast(forWMOCode code: Int) -> String {
        switch code {
        case 0: return "Clear"
        case 1: return "Mainly Clear"
        case 2: return "Partly Cloudy"
        case 3: return "Overcast"
        case 45, 48: return "Fog"
        case 51, 53, 55: return "Drizzle"
        case 56, 57: return "Freezing Drizzle"
        case 61, 63, 65: return "Rain"
        case 66, 67: return "Freezing Rain"
        case 71, 73, 75: return "Snow"
        case 77: return "Snow Grains"
        case 80, 81, 82: return "Rain Showers"
        case 85, 86: return "Snow Showers"
        case 95: return "Thunderstorm"
        case 96, 99: return "Thunderstorm, Hail"
        default: return "Mixed"
        }
    }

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
    subscript(safe index: Int) -> Element? {
        indices.contains(index) ? self[index] : nil
    }
}
