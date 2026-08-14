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
