import Foundation

/// A single "latest telemetry" reading, ready to display on a tile.
struct Reading: Identifiable {
    /// Uses the measurement ID itself as the stable identity for `ForEach`,
    /// since a device reports at most one current value per measurement.
    var id: String { measurementID }
    /// SenseCAP measurement_id string (e.g. "4097" for Temperature).
    let measurementID: String
    /// Human-readable label for this measurement (e.g. "Temperature").
    let label: String
    /// SenseCAP's own unit string for the raw `value` (e.g. "°C").
    let unit: String
    /// The raw measurement value, in SenseCAP's own unit.
    let value: Double
    /// When this reading was taken.
    let time: Date
}

/// The lowest and highest value one measurement reached over a window
/// (the dashboard tiles' "last 24 hours" low/high line), in the same raw
/// unit as the readings it was computed from — converted for display at
/// render time, like `Reading.value`.
struct ValueRange: Equatable {
    /// The lowest value in the window; any finite Double, `<= max`.
    let min: Double
    /// The highest value in the window; any finite Double, `>= min`.
    let max: Double

    /// The range of `values`, or nil if it's empty.
    ///
    /// - Parameter values: Any sequence of finite Doubles, in any order.
    /// - Returns: `ValueRange(min:max:)` of `values`, or nil when there
    ///   are no values to take a range of.
    init?(of values: some Sequence<Double>) {
        var low = Double.infinity
        var high = -Double.infinity
        for value in values {
            low = Swift.min(low, value)
            high = Swift.max(high, value)
        }
        guard low <= high else { return nil }
        self.init(min: low, max: high)
    }

    /// Memberwise initializer (declared explicitly since the failable
    /// `init?(of:)` above suppresses the synthesized one).
    ///
    /// - Parameters:
    ///   - min: The lowest value; must be `<= max`.
    ///   - max: The highest value; must be `>= min`.
    init(min: Double, max: Double) {
        self.min = min
        self.max = max
    }
}

/// One point on a history chart, in SenseCAP's own raw unit — converted to
/// the user's currently-selected display unit at render time (see
/// HistoryChartView), rather than baked in at fetch time, so changing a
/// unit preference while a chart is already loaded updates it immediately
/// with no re-fetch.
struct HistoryPoint: Identifiable {
    /// Synthetic identity — history points have no natural unique key of
    /// their own from the app's point of view, so a fresh UUID is used.
    let id = UUID()
    /// When this point was recorded.
    let date: Date
    /// The raw value at `date`, in SenseCAP's own unit.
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

    /// Human-readable label shown on the range-selector control, in the
    /// user's language.
    var label: String {
        switch self {
        case .day: return String(localized: "24 Hours", comment: "History range picker option")
        case .week: return String(localized: "1 Week", comment: "History range picker option")
        case .month: return String(localized: "1 Month", comment: "History range picker option")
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
