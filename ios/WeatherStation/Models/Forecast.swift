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

    /// WMO weather-code -> icon key, for Open-Meteo's forecast API
    /// (OpenMeteoForecastClient, NWSClient's fallback for locations outside
    /// NWS's US-only coverage — see NWSClient's doc comment). Open-Meteo has
    /// no free-text shortForecast the way NWS does, just this numeric
    /// vocabulary (https://open-meteo.com/en/docs's "WMO Weather interpretation
    /// codes" table), so this is a parallel mapping to forCondition(_:isDaytime:)
    /// above rather than a reuse of it.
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
