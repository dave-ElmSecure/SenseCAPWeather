import Foundation

/// Current air-quality reading — mirrors ios/'s AirQuality.swift (and,
/// beneath that, get_air_quality() in apache/cgi-bin/_air_quality.py). Not a
/// SenseCAP measurement (no measurementID) — Open-Meteo has no per-device
/// data, only location-based, so this pairs with the station's device
/// location rather than the SenseCAP device itself.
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

/// U.S. EPA Air Quality Index tiers — mirrors ios/'s AQIRisk (same
/// breakpoints as _AQI_TIERS in apache/cgi-bin/_air_quality.py). Trimmed of
/// AQIForecast, which iOS uses for its 7-day forecast screen — this app has
/// no forecast screen (see README.md).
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
