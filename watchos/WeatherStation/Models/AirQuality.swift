import Foundation

/// Current air-quality reading — mirrors ios/'s AirQuality.swift (and,
/// beneath that, get_air_quality() in apache/cgi-bin/_air_quality.py). Not a
/// SenseCAP measurement (no measurementID) — Open-Meteo has no per-device
/// data, only location-based, so this pairs with the station's device
/// location rather than the SenseCAP device itself.
struct AirQualityReading {
    let aqi: Int
    let pm2_5: Double?
    let pm10: Double?
    let time: Date
}

/// U.S. EPA Air Quality Index tiers — mirrors ios/'s AQIRisk (same
/// breakpoints as _AQI_TIERS in apache/cgi-bin/_air_quality.py). Trimmed of
/// AQIForecast, which iOS uses for its 7-day forecast screen — this app has
/// no forecast screen (see watchos/README.md).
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
