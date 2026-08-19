import Foundation

/// shortForecast keyword -> icon key — mirrors _ICON_KEYWORDS/_condition_icon()
/// in apache/cgi-bin/_forecast.py, mapped onto SF Symbols instead of the web
/// version's hand-drawn SVGs (same approach as MeasurementInfo/_measurements.py).
enum WeatherIconKey {
    case storm, snow, rain, fog, cloud, cloudMoon, cloudSun, sun, moon

    /// SF Symbol name rendered for this icon key.
    var systemImage: String {
        switch self {
        case .storm: return "cloud.bolt.rain.fill"
        case .snow: return "cloud.snow.fill"
        case .rain: return "cloud.rain.fill"
        case .fog: return "cloud.fog.fill"
        case .cloud: return "cloud.fill"
        case .cloudMoon: return "cloud.moon.fill"
        case .cloudSun: return "cloud.sun.fill"
        case .sun: return "sun.max.fill"
        case .moon: return "moon.stars.fill"
        }
    }

    /// Checked in order; first keyword match wins — same order/logic as
    /// _ICON_KEYWORDS/_condition_icon() in _forecast.py.
    ///
    /// - Parameters:
    ///   - shortForecast: NWS's free-text summary for a forecast period
    ///     (e.g. "Chance Showers And Thunderstorms").
    ///   - isDaytime: Whether this period is a daytime period, per NWS's own
    ///     `isDaytime` flag; used to pick between the day and night variant
    ///     of an icon when the condition text itself doesn't disambiguate.
    /// - Returns: The matching `WeatherIconKey`.
    static func forCondition(_ shortForecast: String, isDaytime: Bool) -> WeatherIconKey {
        let text = shortForecast.lowercased()
        func matches(_ keywords: [String]) -> Bool { keywords.contains { text.contains($0) } }

        if matches(["thunderstorm", "tstorm"]) { return .storm }
        if matches(["snow", "sleet", "flurries", "blizzard", "ice"]) { return .snow }
        if matches(["rain", "showers", "drizzle"]) { return .rain }
        if matches(["fog", "haze", "mist", "smoke"]) { return .fog }
        if text.contains("cloudy") || text.contains("overcast") { return isDaytime ? .cloud : .cloudMoon }
        if text.contains("partly") || text.contains("mostly sunny") || text.contains("mostly clear") {
            return isDaytime ? .cloudSun : .cloudMoon
        }
        return isDaytime ? .sun : .moon
    }

    /// WMO weather-code -> icon key, for Open-Meteo's forecast API
    /// (OpenMeteoForecastClient, NWSClient's fallback for locations outside
    /// NWS's US-only coverage — see NWSClient's doc comment). Open-Meteo has
    /// no free-text shortForecast the way NWS does, just this numeric
    /// vocabulary (https://open-meteo.com/en/docs's "WMO Weather interpretation
    /// codes" table), so this is a parallel mapping to forCondition(_:isDaytime:)
    /// above rather than a reuse of it.
    ///
    /// - Parameters:
    ///   - code: The WMO weather interpretation code reported by Open-Meteo.
    ///   - isDaytime: Whether this period is daytime; used to pick between
    ///     the day and night variant of an icon for clear/partly-cloudy codes.
    /// - Returns: The matching `WeatherIconKey`.
    static func forWMOCode(_ code: Int, isDaytime: Bool) -> WeatherIconKey {
        switch code {
        case 95, 96, 99: return .storm
        case 71, 73, 75, 77, 85, 86: return .snow
        case 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82: return .rain
        case 45, 48: return .fog
        case 3: return isDaytime ? .cloud : .cloudMoon
        case 2: return isDaytime ? .cloudSun : .cloudMoon
        default: return isDaytime ? .sun : .moon // 0 (clear), 1 (mainly clear), and any unrecognized code
        }
    }
}

/// One hourly forecast period from the National Weather Service — mirrors
/// get_hourly_forecast() in apache/cgi-bin/_forecast.py.
struct HourlyForecastPeriod: Identifiable {
    /// Synthetic identity — forecast periods have no natural unique key of
    /// their own from the app's point of view, so a fresh UUID is used.
    let id = UUID()
    /// Start time of this hourly period.
    let time: Date
    /// Forecast temperature for this period, or nil if NWS didn't report one.
    let temperature: Int?
    /// Temperature unit ("F" or "C") for `temperature`.
    let unit: String
    /// Icon to display for this period's conditions.
    let iconKey: WeatherIconKey
    /// NWS's free-text condition summary (e.g. "Sunny").
    let shortForecast: String
    /// Probability of precipitation, percent, or nil if not reported.
    let pop: Int?
    /// Sustained wind speed, as free text (e.g. "10 mph" or "10 to 15 mph"),
    /// or nil if not reported.
    let windSpeed: String?
    /// Wind direction as a 16-point compass label (e.g. "NW"), or nil if not reported.
    let windDirection: String?
    /// Peak wind gust, as free text (e.g. "20 mph"), or nil if NWS didn't
    /// report a gust for this period (typically: gusts weren't notably
    /// higher than the sustained speed above).
    let windGust: String?
}

/// One daily forecast entry — one calendar day, pairing NWS's day/night
/// periods — mirrors get_daily_forecast() in apache/cgi-bin/_forecast.py.
struct DailyForecastPeriod: Identifiable {
    /// Synthetic identity — forecast periods have no natural unique key of
    /// their own from the app's point of view, so a fresh UUID is used.
    let id = UUID()
    /// The calendar date this entry represents.
    let date: Date
    /// Forecast high temperature, or nil if the day-period wasn't reported.
    let high: Int?
    /// Forecast low temperature, or nil if the night-period wasn't reported.
    let low: Int?
    /// Temperature unit ("F" or "C") for `high`/`low`.
    let unit: String
    /// Icon to display for this day's conditions.
    let iconKey: WeatherIconKey
    /// NWS's free-text condition summary (e.g. "Sunny").
    let shortForecast: String
    /// Sustained wind speed, as free text (e.g. "10 mph" or "10 to 15 mph"),
    /// or nil if not reported.
    let windSpeed: String?
    /// Wind direction as a 16-point compass label (e.g. "NW"), or nil if not reported.
    let windDirection: String?
    /// Peak wind gust, as free text (e.g. "20 mph"), or nil if NWS didn't
    /// report a gust for this period (typically: gusts weren't notably
    /// higher than the sustained speed above).
    let windGust: String?
}
