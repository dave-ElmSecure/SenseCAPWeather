import Foundation

/// Label/unit/icon metadata for SenseCAP measurement IDs — mirrors
/// apache/cgi-bin/_measurements.py. Uses SF Symbols instead of the web
/// version's hand-drawn SVGs, since they're the native, free, vector icon
/// set on Apple platforms.
enum MeasurementInfo {
    /// Display metadata for one measurement_id.
    struct Info {
        /// Human-readable label (e.g. "Temperature"), in the user's language.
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
        "4097": Info(label: String(localized: "Temperature"), unit: "°C", systemImage: "thermometer"),
        "4098": Info(label: String(localized: "Humidity"), unit: "%", systemImage: "humidity.fill"),
        "4099": Info(label: String(localized: "Light Intensity"), unit: "Lux", systemImage: "sun.max.fill"),
        "4100": Info(label: String(localized: "CO2"), unit: "ppm", systemImage: "aqi.medium"),
        "4101": Info(label: String(localized: "Barometric Pressure"), unit: "Pa", systemImage: "gauge.with.dots.needle.50percent"),
        "4102": Info(label: String(localized: "Soil Temperature"), unit: "°C", systemImage: "thermometer"),
        "4103": Info(label: String(localized: "Soil Moisture"), unit: "%", systemImage: "drop.fill"),
        "4104": Info(label: String(localized: "Wind Direction"), unit: "°", systemImage: "location.north.line.fill"),
        "4105": Info(label: String(localized: "Wind Speed"), unit: "m/s", systemImage: "wind"),
        "4113": Info(label: String(localized: "Rainfall (hourly)"), unit: "mm/hour", systemImage: "cloud.rain.fill"),
        "4124": Info(label: String(localized: "Water Temperature"), unit: "°C", systemImage: "thermometer"),
        "4190": Info(label: String(localized: "UV Index"), unit: "", systemImage: "sun.max.trianglebadge.exclamationmark.fill"),
        "4191": Info(label: String(localized: "Peak Wind Gust"), unit: "m/s", systemImage: "wind"),
        "4202": Info(label: String(localized: "Dew Point Temperature"), unit: "°C", systemImage: "thermometer"),
        "4203": Info(label: String(localized: "Temperature"), unit: "°C", systemImage: "thermometer"),
        // Displayed as a rolling 24-hour total (see RainAccumulation.swift),
        // not SenseCAP's own raw value for this measurement_id — which is a
        // running total since the station was last reset, not scoped to any
        // particular window. Label reflects that so a viewer isn't misled
        // into reading it as "since reset".
        "4213": Info(label: String(localized: "Rain (Last 24h)"), unit: "mm", systemImage: "cloud.rain.fill"),
    ]

    /// Preferred tile order; anything unlisted sorts after these, by measurement_id.
    private static let priority: [String] = [
        "4097", "4113", "4105", "4213", "4191", "4098",
        "4101", "4104", "4099", "4190", "4100", "4202",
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
        all[measurementID] ?? Info(label: String(localized: "Measurement \(measurementID)", comment: "Tile title for a sensor this app doesn't recognise; the value is its SenseCAP measurement ID"), unit: "", systemImage: "questionmark.circle")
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

    /// Translates one of the 16 English compass-point abbreviations in
    /// `compassPoints` (from `compassLabel(forDegrees:)`, WindRose's sector
    /// names, or an NWS forecast's own `windDirection`) into the user's
    /// language — e.g. "SW" is "SO" in French and "ZW" in Dutch. The English
    /// form stays the canonical one everywhere else so the logic and tests
    /// don't depend on the device language.
    ///
    /// - Parameter point: An English compass abbreviation ("N" ... "NNW").
    /// - Returns: Its translation, or `point` unchanged if it isn't one of
    ///   the 16 (e.g. an unexpected NWS value).
    static func localizedCompassPoint(_ point: String) -> String {
        switch point {
        case "N": return String(localized: "N", comment: "Compass point: north")
        case "NNE": return String(localized: "NNE", comment: "Compass point: north-northeast")
        case "NE": return String(localized: "NE", comment: "Compass point: northeast")
        case "ENE": return String(localized: "ENE", comment: "Compass point: east-northeast")
        case "E": return String(localized: "E", comment: "Compass point: east")
        case "ESE": return String(localized: "ESE", comment: "Compass point: east-southeast")
        case "SE": return String(localized: "SE", comment: "Compass point: southeast")
        case "SSE": return String(localized: "SSE", comment: "Compass point: south-southeast")
        case "S": return String(localized: "S", comment: "Compass point: south")
        case "SSW": return String(localized: "SSW", comment: "Compass point: south-southwest")
        case "SW": return String(localized: "SW", comment: "Compass point: southwest")
        case "WSW": return String(localized: "WSW", comment: "Compass point: west-southwest")
        case "W": return String(localized: "W", comment: "Compass point: west")
        case "WNW": return String(localized: "WNW", comment: "Compass point: west-northwest")
        case "NW": return String(localized: "NW", comment: "Compass point: northwest")
        case "NNW": return String(localized: "NNW", comment: "Compass point: north-northwest")
        default: return point
        }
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

        /// The tier's name for display, in the user's language (the raw
        /// value stays the English name).
        var label: String {
            switch self {
            case .low: return String(localized: "Low", comment: "UV Index risk level")
            case .moderate: return String(localized: "Moderate", comment: "UV Index risk level")
            case .high: return String(localized: "High", comment: "UV Index risk level")
            case .veryHigh: return String(localized: "Very High", comment: "UV Index risk level")
            case .extreme: return String(localized: "Extreme", comment: "UV Index risk level")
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
