import Foundation

/// shortForecast keyword -> icon key — mirrors _ICON_KEYWORDS/_condition_icon()
/// in apache/cgi-bin/_forecast.py, mapped onto SF Symbols instead of the web
/// version's hand-drawn SVGs (same approach as MeasurementInfo/_measurements.py).
enum WeatherIconKey {
    case storm, snow, rain, fog, cloud, cloudMoon, cloudSun, sun, moon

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
}

/// One hourly forecast period from the National Weather Service — mirrors
/// get_hourly_forecast() in apache/cgi-bin/_forecast.py.
struct HourlyForecastPeriod: Identifiable {
    let id = UUID()
    let time: Date
    let temperature: Int?
    let unit: String
    let iconKey: WeatherIconKey
    let shortForecast: String
    let pop: Int?
}

/// One daily forecast entry — one calendar day, pairing NWS's day/night
/// periods — mirrors get_daily_forecast() in apache/cgi-bin/_forecast.py.
struct DailyForecastPeriod: Identifiable {
    let id = UUID()
    let date: Date
    let high: Int?
    let low: Int?
    let unit: String
    let iconKey: WeatherIconKey
    let shortForecast: String
}
