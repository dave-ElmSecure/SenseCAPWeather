import Foundation

/// A single "latest telemetry" reading, ready to display on a row. Mirrors
/// ios/'s Reading — trimmed of HistoryPoint/HistoryRange, since this app has
/// no history-chart screen (a 41mm/45mm face has no good place to put one;
/// see README.md).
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
    /// When this reading was taken.
    let time: Date
}

/// The lowest and highest value one measurement reached over a window
/// (the dashboard rows' "last 24 hours" low/high line), in the same raw
/// unit as the readings it was computed from — converted for display at
/// render time, like `Reading.value`. Identical to ios/'s `ValueRange`.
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
