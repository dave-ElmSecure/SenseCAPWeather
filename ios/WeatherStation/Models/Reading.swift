import Foundation

/// A single "latest telemetry" reading, ready to display on a tile.
struct Reading: Identifiable {
    var id: String { measurementID }
    let measurementID: String
    let label: String
    let unit: String
    let value: Double
    let display: String
    let time: Date
}

/// One point on a history chart (already unit-converted).
struct HistoryPoint: Identifiable {
    let id = UUID()
    let date: Date
    let value: Double
}

/// Preset history ranges — mirrors HISTORY_RANGES in
/// apache/cgi-bin/_weather_readings.py (same span/limit values), so the app
/// and the web dashboard request comparable amounts of data.
enum HistoryRange: String, CaseIterable, Identifiable, Hashable {
    case day = "24h"
    case week = "7d"
    case month = "30d"

    var id: String { rawValue }

    var label: String {
        switch self {
        case .day: return "24 Hours"
        case .week: return "1 Week"
        case .month: return "1 Month"
        }
    }

    var spanSeconds: TimeInterval {
        switch self {
        case .day: return 24 * 3600
        case .week: return 7 * 24 * 3600
        case .month: return 30 * 24 * 3600
        }
    }

    /// Safety cap on returned records — see the comment on
    /// HISTORY_RANGES in _weather_readings.py for why this exists.
    var limit: Int {
        switch self {
        case .day: return 600
        case .week: return 3000
        case .month: return 6000
        }
    }
}
