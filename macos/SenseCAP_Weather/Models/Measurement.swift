import Foundation

/// Label/unit/icon metadata for SenseCAP measurement IDs — mirrors
/// apache/cgi-bin/_measurements.py. Uses SF Symbols instead of the web
/// version's hand-drawn SVGs, since they're the native, free, vector icon
/// set on Apple platforms.
enum MeasurementInfo {
    /// Display metadata for one measurement_id.
    struct Info {
        /// Human-readable label (e.g. "Air Temperature").
        let label: String
        /// SenseCAP's own unit string for this measurement (e.g. "°C").
        let unit: String
        /// SF Symbol name shown on the tile for this measurement.
        let systemImage: String
    }

    /// measurement_id -> display metadata, for every sensor type relevant
    /// to a weather station. Anything not listed here falls back to
    /// `info(for:)`'s generic default.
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
        // Displayed as a rolling 24-hour total (see RainAccumulation.swift),
        // not SenseCAP's own raw value for this measurement_id — which is a
        // running total since the station was last reset, not scoped to any
        // particular window. Label reflects that so a viewer isn't misled
        // into reading it as "since reset".
        "4213": Info(label: "Rain (Last 24h)", unit: "mm", systemImage: "cloud.rain.fill"),
    ]

    /// Preferred tile order; anything unlisted sorts after these, by measurement_id.
    private static let priority: [String] = [
        "4097", "4098", "4101", "4105", "4104", "4191",
        "4113", "4213", "4099", "4190", "4100", "4202",
    ]

    /// Sort key placing readings in the app's preferred display order.
    ///
    /// - Parameter measurementID: SenseCAP measurement_id string to rank.
    /// - Returns: A tuple `(rank, measurementID)` suitable for sorting —
    ///   `rank` is the measurement's position in `priority` (0 = shown
    ///   first); anything not in `priority` sorts after every prioritized
    ///   measurement, with ties broken alphabetically by `measurementID`.
    static func sortKey(_ measurementID: String) -> (Int, String) {
        (priority.firstIndex(of: measurementID) ?? priority.count, measurementID)
    }

    /// Looks up display metadata for a measurement_id.
    ///
    /// - Parameter measurementID: SenseCAP measurement_id string to look up.
    /// - Returns: The registered `Info` for `measurementID`, or a generic
    ///   fallback ("Measurement <id>", no unit, question-mark icon) if it
    ///   isn't one of the recognized weather-station measurement types.
    static func info(for measurementID: String) -> Info {
        all[measurementID] ?? Info(label: "Measurement \(measurementID)", unit: "", systemImage: "questionmark.circle")
    }

    /// The 16 standard compass-rose point labels, in clockwise order
    /// starting at North (index 0).
    private static let compassPoints = [
        "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
    ]

    /// Converts a wind-direction bearing to a 16-point compass label.
    ///
    /// - Parameter degrees: Wind-direction bearing in degrees; normalized
    ///   modulo 360 so negative values or values >= 360 wrap correctly.
    /// - Returns: One of the 16 labels in `compassPoints`.
    static func compassLabel(forDegrees degrees: Double) -> String {
        let normalized = degrees.truncatingRemainder(dividingBy: 360)
        let positive = normalized < 0 ? normalized + 360 : normalized
        let index = Int((positive / 22.5).rounded()) % 16
        return compassPoints[index]
    }

    /// Severity + label per the standard UV Index risk scale.
    enum UVRisk: String {
        case low = "Low", moderate = "Moderate", high = "High", veryHigh = "Very High", extreme = "Extreme"

        /// The badge color tier this UV Index category renders in.
        var severity: Severity {
            switch self {
            case .low: return .good
            case .moderate: return .warning
            case .high: return .serious
            case .veryHigh, .extreme: return .critical
            }
        }
    }

    /// Classifies a raw UV Index reading into its risk tier.
    ///
    /// - Parameter value: UV Index reading; valid range is non-negative,
    ///   typically 0-11+.
    /// - Returns: The matching `UVRisk` case.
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
