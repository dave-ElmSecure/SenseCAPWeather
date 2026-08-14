import Foundation

/// Label/unit/icon metadata for SenseCAP measurement IDs — mirrors
/// apache/cgi-bin/_measurements.py. Uses SF Symbols instead of the web
/// version's hand-drawn SVGs, since they're the native, free, vector icon
/// set on iOS.
enum MeasurementInfo {
    struct Info {
        let label: String
        let unit: String
        let systemImage: String
    }

    static let all: [String: Info] = [
        "4097": Info(label: "Air Temperature", unit: "°C", systemImage: "thermometer"),
        "4098": Info(label: "Air Humidity", unit: "%", systemImage: "humidity.fill"),
        "4099": Info(label: "Light Intensity", unit: "Lux", systemImage: "sun.max.fill"),
        "4100": Info(label: "CO2", unit: "ppm", systemImage: "aqi.medium"),
        "4101": Info(label: "Barometric Pressure", unit: "Pa", systemImage: "gauge.with.dots.needle.50percent"),
        "4102": Info(label: "Soil Temperature", unit: "°C", systemImage: "thermometer"),
        "4103": Info(label: "Soil Moisture", unit: "%", systemImage: "drop.fill"),
        "4104": Info(label: "Wind Direction", unit: "°", systemImage: "location.north.line.fill"),
        "4105": Info(label: "Wind Speed", unit: "m/s", systemImage: "wind"),
        "4113": Info(label: "Rainfall (hourly)", unit: "mm/hour", systemImage: "cloud.rain.fill"),
        "4124": Info(label: "Water Temperature", unit: "°C", systemImage: "thermometer"),
        "4190": Info(label: "UV Index", unit: "", systemImage: "sun.max.trianglebadge.exclamationmark.fill"),
        "4191": Info(label: "Peak Wind Gust", unit: "m/s", systemImage: "wind"),
        "4202": Info(label: "Dew Point Temperature", unit: "°C", systemImage: "thermometer"),
        "4203": Info(label: "Temperature", unit: "°C", systemImage: "thermometer"),
        "4213": Info(label: "Rain Accumulation", unit: "mm", systemImage: "cloud.rain.fill"),
    ]

    /// Preferred tile order; anything unlisted sorts after these, by measurement_id.
    private static let priority: [String] = [
        "4097", "4098", "4101", "4105", "4104", "4191",
        "4113", "4213", "4099", "4190", "4100", "4202",
    ]

    static func sortKey(_ measurementID: String) -> (Int, String) {
        (priority.firstIndex(of: measurementID) ?? priority.count, measurementID)
    }

    static func info(for measurementID: String) -> Info {
        all[measurementID] ?? Info(label: "Measurement \(measurementID)", unit: "", systemImage: "questionmark.circle")
    }

    private static let compassPoints = [
        "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
    ]

    static func compassLabel(forDegrees degrees: Double) -> String {
        let normalized = degrees.truncatingRemainder(dividingBy: 360)
        let positive = normalized < 0 ? normalized + 360 : normalized
        let index = Int((positive / 22.5).rounded()) % 16
        return compassPoints[index]
    }

    /// Severity + label per the standard UV Index risk scale. Kept as a plain
    /// enum (no SwiftUI import) — Views/TileView.swift maps severity to color.
    enum UVRisk: String {
        case low = "Low", moderate = "Moderate", high = "High", veryHigh = "Very High", extreme = "Extreme"

        enum Severity { case good, warning, serious, critical }

        var severity: Severity {
            switch self {
            case .low: return .good
            case .moderate: return .warning
            case .high: return .serious
            case .veryHigh, .extreme: return .critical
            }
        }
    }

    static func uvRisk(forIndex value: Double) -> UVRisk {
        switch value {
        case ..<3: return .low
        case 3..<6: return .moderate
        case 6..<8: return .high
        case 8..<11: return .veryHigh
        default: return .extreme
        }
    }
}
