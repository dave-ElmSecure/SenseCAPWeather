import Foundation

/// A single "latest telemetry" reading, ready to display on a tile.
struct Reading: Identifiable {
    /// Uses the measurement ID itself as the stable identity for `ForEach`,
    /// since a device reports at most one current value per measurement.
    var id: String { measurementID }
    /// SenseCAP measurement_id string (e.g. "4097" for Air Temperature).
    let measurementID: String
    /// Human-readable label for this measurement (e.g. "Air Temperature").
    let label: String
    /// SenseCAP's own unit string for the raw `value` (e.g. "°C").
    let unit: String
    /// The raw measurement value, in SenseCAP's own unit.
    let value: Double
    /// Pre-formatted display string (unit-converted/labeled per
    /// ReadingFormatter), ready to show directly on a tile.
    let display: String
    /// When this reading was taken.
    let time: Date
}

/// One point on a history chart (already unit-converted).
struct HistoryPoint: Identifiable {
    /// Synthetic identity — history points have no natural unique key of
    /// their own from the app's point of view, so a fresh UUID is used.
    let id = UUID()
    /// When this point was recorded.
    let date: Date
    /// The (already unit-converted) value at `date`.
    let value: Double
}

/// Preset history ranges — mirrors HISTORY_RANGES in
/// apache/cgi-bin/_weather_readings.py (same span/limit values), so the app
/// and the web dashboard request comparable amounts of data.
enum HistoryRange: String, CaseIterable, Identifiable, Hashable {
    /// Last 24 hours.
    case day = "24h"
    /// Last 7 days.
    case week = "7d"
    /// Last 30 days.
    case month = "30d"

    /// Stable identity for `ForEach`/`Picker` use — just the raw string value.
    var id: String { rawValue }

    /// Human-readable label shown on the range-selector control.
    var label: String {
        switch self {
        case .day: return "24 Hours"
        case .week: return "1 Week"
        case .month: return "1 Month"
        }
    }

    /// Length of the lookback window, in seconds, ending "now."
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
