import Foundation

/// Current air-quality reading — mirrors get_air_quality() in
/// apache/cgi-bin/_air_quality.py. Not a SenseCAP measurement (no
/// measurementID) — Open-Meteo has no per-device data, only location-based,
/// so this pairs with a device location rather than the SenseCAP device.
struct AirQualityReading {
    let aqi: Int
    let pm2_5: Double?
    let pm10: Double?
    let time: Date
}

/// U.S. EPA Air Quality Index tiers — mirrors _AQI_TIERS in
/// apache/cgi-bin/_air_quality.py (same breakpoints), collapsed onto the
/// same 4-severity badge palette as UV risk (Unhealthy/Very Unhealthy/
/// Hazardous all render "critical" but keep their own label text).
enum AQIRisk: String {
    case good = "Good"
    case moderate = "Moderate"
    case unhealthySensitive = "Unhealthy for Sensitive Groups"
    case unhealthy = "Unhealthy"
    case veryUnhealthy = "Very Unhealthy"
    case hazardous = "Hazardous"

    var severity: Severity {
        switch self {
        case .good: return .good
        case .moderate: return .warning
        case .unhealthySensitive: return .serious
        case .unhealthy, .veryUnhealthy: return .critical
        case .hazardous: return .critical
        }
    }

    static func tier(forAQI aqi: Int) -> AQIRisk {
        switch aqi {
        case ..<51: return .good
        case 51..<101: return .moderate
        case 101..<151: return .unhealthySensitive
        case 151..<201: return .unhealthy
        case 201..<301: return .veryUnhealthy
        default: return .hazardous
        }
    }
}

/// AQI figures for use alongside the NWS forecast on ForecastView — mirrors
/// get_air_quality_forecast() in apache/cgi-bin/_air_quality.py. Open-Meteo's
/// AQI forecast horizon (~4-5 days) is shorter than NWS's 7-day one, so
/// `nearestHourlyAQI`/`dailyAQI` legitimately return nil for the last day or
/// two — callers just omit the AQI figure for that period, not an error.
struct AQIForecast {
    /// epoch ms -> AQI.
    let hourly: [Int64: Int]
    /// "yyyy-MM-dd" (device-local date) -> max AQI that day.
    let daily: [String: Int]

    static let empty = AQIForecast(hourly: [:], daily: [:])

    /// Looks up the AQI for the hour nearest `date`, within `toleranceSeconds`
    /// (handles the NWS and Open-Meteo hourly grids not landing on the exact
    /// same minute) — mirrors nearest_hourly_aqi() in _air_quality.py.
    func nearestHourlyAQI(for date: Date, toleranceSeconds: TimeInterval = 30 * 60) -> Int? {
        let epochMs = Int64((date.timeIntervalSince1970 * 1000).rounded())
        if let exact = hourly[epochMs] { return exact }
        let toleranceMs = Int64(toleranceSeconds * 1000)
        var best: Int?
        var bestDelta = toleranceMs + 1
        for (candidateMs, value) in hourly {
            let delta = abs(candidateMs - epochMs)
            if delta < bestDelta {
                best = value
                bestDelta = delta
            }
        }
        return bestDelta <= toleranceMs ? best : nil
    }

    /// Buckets by calendar date in `timeZone` (matching how a person thinks
    /// of "today"/"tomorrow"), not by UTC date — mirrors _air_quality.py's
    /// `daily` dict, keyed by local date in the station's configured
    /// timezone there; this app has no equivalent config setting, so it
    /// uses the device's own current timezone instead.
    func dailyAQI(for date: Date, timeZone: TimeZone = .current) -> Int? {
        daily[Self.dateKey(for: date, timeZone: timeZone)]
    }

    static func dateKey(for date: Date, timeZone: TimeZone = .current) -> String {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.timeZone = timeZone
        formatter.locale = Locale(identifier: "en_US_POSIX")
        return formatter.string(from: date)
    }
}
