import Foundation

/// Current air-quality reading — mirrors get_air_quality() in
/// apache/cgi-bin/_air_quality.py. Not a SenseCAP measurement (no
/// measurementID) — Open-Meteo has no per-device data, only location-based,
/// so this pairs with a device location rather than the SenseCAP device.
struct AirQualityReading {
    /// Current U.S. Air Quality Index value.
    let aqi: Int
    /// Current PM2.5 concentration, µg/m³, or nil if Open-Meteo doesn't report it.
    let pm2_5: Double?
    /// Current PM10 concentration, µg/m³, or nil if Open-Meteo doesn't report it.
    let pm10: Double?
    /// The timestamp this reading represents.
    let time: Date
}

/// U.S. EPA Air Quality Index tiers — mirrors _AQI_TIERS in
/// apache/cgi-bin/_air_quality.py (same breakpoints), collapsed onto the
/// same 4-severity badge palette as UV risk (Unhealthy/Very Unhealthy/
/// Hazardous all render "critical" but keep their own label text).
enum AQIRisk: String {
    /// AQI 0-50.
    case good = "Good"
    /// AQI 51-100.
    case moderate = "Moderate"
    /// AQI 101-150.
    case unhealthySensitive = "Unhealthy for Sensitive Groups"
    /// AQI 151-200.
    case unhealthy = "Unhealthy"
    /// AQI 201-300.
    case veryUnhealthy = "Very Unhealthy"
    /// AQI 301 and above.
    case hazardous = "Hazardous"

    /// The badge color tier this AQI category renders in.
    var severity: Severity {
        switch self {
        case .good: return .good
        case .moderate: return .warning
        case .unhealthySensitive: return .serious
        case .unhealthy, .veryUnhealthy: return .critical
        case .hazardous: return .critical
        }
    }

    /// The tier's name for display, in the user's language. The raw value
    /// stays the EPA's English name, matching the web dashboard.
    var label: String {
        switch self {
        case .good: return String(localized: "Good", comment: "Air Quality Index category")
        case .moderate: return String(localized: "Moderate", comment: "Air Quality Index category")
        case .unhealthySensitive: return String(localized: "Unhealthy for Sensitive Groups", comment: "Air Quality Index category")
        case .unhealthy: return String(localized: "Unhealthy", comment: "Air Quality Index category")
        case .veryUnhealthy: return String(localized: "Very Unhealthy", comment: "Air Quality Index category")
        case .hazardous: return String(localized: "Hazardous", comment: "Air Quality Index category")
        }
    }

    /// Classifies a raw AQI value into its EPA tier.
    ///
    /// - Parameter aqi: The U.S. Air Quality Index value to classify.
    /// - Returns: The matching `AQIRisk` case.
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

    /// A forecast with no data at all, used as the fallback when the
    /// Open-Meteo fetch itself fails (so the NWS forecast can still render
    /// without any AQI figures rather than failing the whole section).
    static let empty = AQIForecast(hourly: [:], daily: [:])

    /// Looks up the AQI for the hour nearest `date`, within `toleranceSeconds`
    /// (handles the NWS and Open-Meteo hourly grids not landing on the exact
    /// same minute) — mirrors nearest_hourly_aqi() in _air_quality.py.
    ///
    /// - Parameters:
    ///   - date: The target timestamp to find the nearest hourly AQI reading for.
    ///   - toleranceSeconds: Maximum allowed distance, in seconds, between
    ///     `date` and the nearest available hourly timestamp before giving
    ///     up and returning nil. Defaults to 30 minutes.
    /// - Returns: The AQI value for the closest hour within `toleranceSeconds`,
    ///   or nil if nothing is close enough.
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
    ///
    /// - Parameters:
    ///   - date: The date to look up the day's max AQI for.
    ///   - timeZone: Timezone used to resolve `date` to a calendar date.
    ///     Defaults to the device's current timezone.
    /// - Returns: That calendar date's max AQI, or nil if Open-Meteo's
    ///   forecast horizon doesn't cover it.
    func dailyAQI(for date: Date, timeZone: TimeZone = .current) -> Int? {
        daily[Self.dateKey(for: date, timeZone: timeZone)]
    }

    /// Formats `date` as a "yyyy-MM-dd" key in `timeZone`, matching the
    /// format `daily`'s keys use.
    ///
    /// - Parameters:
    ///   - date: The date to format.
    ///   - timeZone: Timezone to resolve the calendar date in. Defaults to
    ///     the device's current timezone.
    /// - Returns: The "yyyy-MM-dd" string key.
    static func dateKey(for date: Date, timeZone: TimeZone = .current) -> String {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.timeZone = timeZone
        formatter.locale = Locale(identifier: "en_US_POSIX")
        return formatter.string(from: date)
    }
}
