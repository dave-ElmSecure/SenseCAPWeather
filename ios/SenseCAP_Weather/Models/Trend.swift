import Foundation

/// How a measurement has changed over the last `Trend.windowSeconds`, in
/// SenseCAP's raw unit — the value at the start of the window and the
/// newest value. Converted for display at render time (see
/// `Trend.displayString`), like `Reading.value`.
struct ValueTrend: Equatable {
    /// The reading closest to `windowSeconds` before the newest one (raw unit).
    let from: Double
    /// The newest reading (raw unit).
    let to: Double
}

/// The 3-hour trend shown on the Temperature and Barometric Pressure
/// tiles (e.g. "+1.2 hPa in 3h", with a rising/falling/steady arrow). A
/// falling barometer is the classic home-station forecasting signal, and
/// three hours is the standard window for it (the WMO's "pressure
/// tendency"). Computed from the same all-measurements 24-hour history the
/// tiles' low/high line already downloads, so it costs no extra requests.
/// Mirrors apache/cgi-bin/_weather_readings.py's `trend_from_points()`.
enum Trend {
    /// The trend window, in seconds — 3 hours. Fixed; not user-configurable.
    static let windowSeconds: TimeInterval = 3 * 3600

    /// How far the reading used as the window's start may be from exactly
    /// `windowSeconds` before the newest one, in seconds — 45 minutes, so a
    /// few missed ~5-minute reports don't hide the trend, but a gap of
    /// hours doesn't pass off a 6-hour change as a 3-hour one.
    static let toleranceSeconds: TimeInterval = 45 * 60

    /// The measurements that get a trend line, and the change (in their raw
    /// unit) below which they count as "steady": Temperature 0.5 °C
    /// (about 1 °F), Barometric Pressure 70 Pa (0.7 hPa, about 0.02 inHg —
    /// the usual barometer "steady" band).
    static let steadyThresholds: [String: Double] = ["4097": 0.5, "4101": 70]

    /// Which way a trend points, for its arrow.
    enum Direction: Equatable {
        /// Up by at least the measurement's steady threshold.
        case rising
        /// Down by at least the measurement's steady threshold.
        case falling
        /// Changed by less than the steady threshold either way.
        case steady

        /// SF Symbol name for this direction's arrow.
        var systemImage: String {
            switch self {
            case .rising: return "arrow.up.right"
            case .falling: return "arrow.down.right"
            case .steady: return "arrow.right"
            }
        }
    }

    /// Works out the trend over the last `windowSeconds` from one
    /// measurement's history.
    ///
    /// - Parameter pointsAscending: The measurement's readings, ascending by
    ///   date (any number, any spacing).
    /// - Returns: The newest value and the value of the reading closest to
    ///   `windowSeconds` before it, or nil if no reading is within
    ///   `toleranceSeconds` of that time (too little history, or a gap).
    static func trend(from pointsAscending: [(date: Date, value: Double)]) -> ValueTrend? {
        guard let newest = pointsAscending.last else { return nil }
        let target = newest.date.addingTimeInterval(-windowSeconds)
        var best: (date: Date, value: Double)?
        for point in pointsAscending.dropLast() {
            let distance = abs(point.date.timeIntervalSince(target))
            if distance <= toleranceSeconds,
               best.map({ distance < abs($0.date.timeIntervalSince(target)) }) ?? true {
                best = point
            }
        }
        return best.map { ValueTrend(from: $0.value, to: newest.value) }
    }

    /// Classifies a trend against its measurement's steady threshold.
    ///
    /// - Parameters:
    ///   - trend: The trend, in raw units.
    ///   - measurementID: Its measurement; one without a threshold in
    ///     `steadyThresholds` uses 0 (any change counts).
    /// - Returns: `.rising`, `.falling`, or `.steady`.
    static func direction(of trend: ValueTrend, measurementID: String) -> Direction {
        let change = trend.to - trend.from
        let threshold = steadyThresholds[measurementID] ?? 0
        if abs(change) < threshold || change == 0 { return .steady }
        return change > 0 ? .rising : .falling
    }

    /// The trend's display text, e.g. "+1.2 hPa in 3h" or "−0.04 inHg in 3h",
    /// in the user's units. The change is the difference of the two
    /// converted values (so a temperature change converts as a difference,
    /// with no +32 offset), with two decimals for inHg and one otherwise.
    ///
    /// - Parameters:
    ///   - trend: The trend, in raw units.
    ///   - measurementID: Its measurement ("4097" or "4101").
    ///   - unit: SenseCAP's raw unit for it, used if it has no conversion.
    ///   - preferences: The user's display units.
    /// - Returns: The signed change, unit, and window.
    static func displayString(of trend: ValueTrend, measurementID: String, unit: String,
                              preferences: UnitPreferences) -> String {
        let from = ReadingFormatter.chartValue(measurementID: measurementID, rawValue: trend.from,
                                               fallbackUnit: unit, preferences: preferences)
        let to = ReadingFormatter.chartValue(measurementID: measurementID, rawValue: trend.to,
                                             fallbackUnit: unit, preferences: preferences)
        let decimals = to.unit == "inHg" ? 2 : 1
        var number = String(format: "%+.\(decimals)f", to.value - from.value)
        // A change that rounds to zero would otherwise read "+0.0"/"-0.0".
        if Double(number) == 0 { number = String(format: "%.\(decimals)f", 0.0) }
        number = number.replacingOccurrences(of: "-", with: "−") // typographic minus
        let suffix = to.unit.isEmpty ? "" : " \(to.unit)"
        return String(localized: "\(number)\(suffix) in 3h",
                      comment: "Tile trend: a signed change and its unit, e.g. \"+1.2 °C\", over the last 3 hours")
    }
}

/// What the dashboard tiles derive from the last 24 hours of history — see
/// `SenseCAPClient.fetchDailySummary()`. All values in SenseCAP's raw units.
struct DailySummary: Equatable {
    /// Each measurement's 24-hour low/high, keyed by measurement_id.
    var extremes: [String: ValueRange]
    /// The 3-hour trend for each measurement in `Trend.steadyThresholds`
    /// that had enough history, keyed by measurement_id.
    var trends: [String: ValueTrend]
    /// Every measurement's raw readings over the 24 hours, keyed by
    /// measurement_id — for the Wind Rose and today's Records line.
    var series: [String: [TimedValue]] = [:]
}
