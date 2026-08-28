import Foundation

/// Turns SenseCAP's Rain Accumulation measurement (`4213`) — a running
/// total *since the station was last reset*, not scoped to any
/// particular window — into a rolling 24-hour total for display. Mirrors
/// apache/cgi-bin/_weather_readings.py's `rolling_rain_total_mm()`/
/// `RAIN_ACCUMULATION_MEASUREMENT_ID` (see that module's doc comments for
/// the full reasoning) and the equivalent daemon-side trackers
/// (`daemons/publishers/weather_underground/src/daily_rain_tracker.py`,
/// `daemons/publishers/cwop/src/rain_tracker.py`) — same delta-summing
/// idea, reimplemented independently here per this codebase's usual
/// "duplicate rather than share" approach between platform targets (see
/// the root CLAUDE.md's "Architecture").
///
/// Unlike those daemons — long-running background processes that see one
/// new reading at a time and so need to persist a running total across
/// restarts — this is a plain client that re-fetches the last 24 hours of
/// history from SenseCAP on every refresh (`SenseCAPClient`'s private
/// `fetchRainAccumulationLast24hValues()` — see its doc comment for why
/// this app doesn't have a public `fetchHistory()` the way `ios`/`macos`
/// do), so there is no local state to persist: `rollingTotal(from:)` is a
/// pure function computed fresh from whatever series of values its caller
/// supplies.
enum RainAccumulation {
    /// SenseCAP measurement_id for Rain Accumulation.
    static let measurementID = "4213"

    /// Sums the rain that fell across an ascending series of raw Rain
    /// Accumulation readings.
    ///
    /// Sums only the (non-negative) increase between each consecutive
    /// value. If the raw counter is ever found to be *lower* than the
    /// value before it, that means the station's own counter was reset
    /// independently (a reboot or a manual reset) sometime between those
    /// two readings — there's no way to know exactly how much rain fell
    /// in the gap right around that reset, so the whole post-reset
    /// reading is counted as new rain rather than lost (best-effort, same
    /// spirit as the daemon-side trackers' identical caveat).
    ///
    /// Takes plain `[Double]` rather than `[HistoryPoint]` (`ios`/`macos`'s
    /// richer history-point type, not carried over here — see
    /// `Models/Reading.swift`'s doc comment) — this only ever needs each
    /// point's value, not its timestamp, as long as the caller already
    /// sorted them ascending by time.
    ///
    /// - Parameter valuesAscending: Raw "4213" values, in SenseCAP's own
    ///   unit (mm), sorted ascending by the time each was recorded — see
    ///   `SenseCAPClient.fetchRainAccumulationLast24hValues()`.
    /// - Returns: Total rain across the series, in millimeters, always
    ///   `>= 0` — including when `valuesAscending` has fewer than two
    ///   entries (nothing to compute a delta from yet).
    static func rollingTotal(from valuesAscending: [Double]) -> Double {
        var total = 0.0
        var previousValue: Double?
        for value in valuesAscending {
            if let previous = previousValue {
                let delta = value >= previous ? value - previous : value
                total += max(0, delta)
            }
            previousValue = value
        }
        return max(0, total)
    }
}
