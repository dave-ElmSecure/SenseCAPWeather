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
/// restarts — this is a plain client that re-fetches the last 24 hours
/// of history from SenseCAP on every refresh (`SenseCAPClient.fetchHistory`),
/// so there is no local state to persist: `rollingTotal(from:)` is a pure
/// function computed fresh from whatever window of points its caller
/// supplies.
enum RainAccumulation {
    /// SenseCAP measurement_id for Rain Accumulation.
    static let measurementID = "4213"

    /// Width of the trailing window each point of a Rain Accumulation
    /// *chart* covers: 24 hours, in seconds. Matches the window
    /// `rollingTotal(from:)` is used for on the dashboard tile, so the
    /// newest point on any of the chart's ranges is the same figure the
    /// "Rain (Last 24h)" tile shows.
    static let trailingWindowSeconds: TimeInterval = 24 * 3600

    /// Re-expresses an ascending series of raw Rain Accumulation readings as
    /// a *trailing-window* rainfall series: each point's value is the rain
    /// that fell in the 24 hours ending at that point's own time.
    ///
    /// Exists because SenseCAP reports "4213" as a running total since the
    /// station was last reset, so plotting it raw — the way every other
    /// measurement is plotted — draws a line that only ever climbs, at a
    /// magnitude and baseline unrelated to the "Rain (Last 24h)" tile the
    /// chart was opened from. Plotted this way, every point answers the same
    /// question the tile does ("how much rain in the last 24 hours?"), just
    /// asked at that point's own moment rather than at "now", and the
    /// newest point equals the tile's own figure.
    ///
    /// Each point's total is computed against a reset-safe running
    /// cumulative (the same per-reading delta rule as `rollingTotal(from:)`,
    /// including its treatment of a mid-window station reset) rather than by
    /// subtracting two raw readings directly — a raw subtraction across a
    /// reset would report *negative* rainfall.
    ///
    /// `pointsAscending` is expected to reach back a full `window` *before*
    /// `displayStart`, so that the very first plotted point already has a
    /// complete window behind it — that's why the callers fetch more history
    /// than they display. Where that lead-in isn't available anyway (a
    /// station newer than the window, say), the total is computed from
    /// whatever history there is, which under-reports rather than failing.
    ///
    /// - Parameters:
    ///   - pointsAscending: Raw "4213" points, in SenseCAP's own unit (mm),
    ///     sorted ascending by time — i.e. what
    ///     `SenseCAPClient.fetchHistory(measurementID:range:leadInSeconds:)`
    ///     returns.
    ///   - window: Width of the trailing window each point covers, in
    ///     seconds. Defaults to `trailingWindowSeconds` (24 hours); must be
    ///     `> 0`.
    ///   - displayStart: Points earlier than this are used only as lead-in
    ///     for later points' windows, and aren't returned.
    /// - Returns: One point per input point at or after `displayStart`, in
    ///   the same order, each carrying its trailing-window total in
    ///   millimeters (always `>= 0`). Empty if no input point is that
    ///   recent.
    static func trailingTotals(
        from pointsAscending: [HistoryPoint],
        window: TimeInterval = trailingWindowSeconds,
        displayStart: Date
    ) -> [HistoryPoint] {
        // Pass 1: a monotonically non-decreasing "rain so far" figure for
        // each reading, summing only non-negative deltas — the series a
        // window total can safely be taken as a difference of.
        var cumulative: [Double] = []
        cumulative.reserveCapacity(pointsAscending.count)
        var runningTotal = 0.0
        var previousValue: Double?
        for point in pointsAscending {
            if let previous = previousValue {
                runningTotal += max(0, point.value >= previous ? point.value - previous : point.value)
            }
            cumulative.append(runningTotal)
            previousValue = point.value
        }

        // Pass 2: each point's total is its own cumulative minus the
        // cumulative at the first reading inside its window — the same
        // baseline `rollingTotal(from:)` effectively uses (the earliest
        // reading in a window contributes nothing to that window's total),
        // which is what makes the newest point here equal the tile's figure
        // exactly. Rain that fell between the last reading before the window
        // and the first one inside it is therefore left out rather than
        // counted whole. `windowIndex` only ever moves forward, so this
        // stays O(n) overall rather than searching back from every point.
        var totals: [HistoryPoint] = []
        var windowIndex = 0
        for index in pointsAscending.indices {
            let point = pointsAscending[index]
            let windowStart = point.date.addingTimeInterval(-window)
            while windowIndex < index, pointsAscending[windowIndex].date < windowStart {
                windowIndex += 1
            }
            // windowIndex == 0 with history that doesn't reach a full window
            // back means a baseline of 0 — see this function's doc comment.
            guard point.date >= displayStart else { continue }
            totals.append(HistoryPoint(date: point.date, value: max(0, cumulative[index] - cumulative[windowIndex])))
        }
        return totals
    }

    /// The rain that fell during one stretch of time — the figure a Rain
    /// Accumulation history chart shows as "Total" for whatever it's
    /// currently displaying (the whole selected range, or the zoomed-in
    /// window), recomputed on every zoom/scroll.
    ///
    /// Applies `rollingTotal(from:)` to just the raw readings inside
    /// `window`, so it follows the same rules as the dashboard tile: only
    /// non-negative increases between consecutive readings count, a
    /// station reset counts its whole post-reset reading as new rain, and
    /// the first reading inside the window is the baseline (rain between
    /// the last reading before the window and the first one inside it is
    /// left out). That's also why this needs the *raw* series rather than
    /// the trailing 24-hour totals the chart plots: those overlap, so no
    /// combination of them gives the rain in an arbitrary window.
    ///
    /// - Parameters:
    ///   - pointsAscending: Raw "4213" points, in SenseCAP's own unit (mm),
    ///     sorted ascending by time — may include the chart's lead-in
    ///     history from before `window`, which is simply ignored.
    ///   - window: The time span to total, endpoints inclusive.
    /// - Returns: Millimeters of rain that fell during `window`, always
    ///   `>= 0`; nil if no reading falls inside `window` at all (nothing
    ///   to measure from — e.g. zoomed into a gap in the data), and `0`
    ///   if exactly one does.
    static func total(from pointsAscending: [HistoryPoint], in window: ClosedRange<Date>) -> Double? {
        let values = pointsAscending.filter { window.contains($0.date) }.map(\.value)
        guard !values.isEmpty else { return nil }
        return rollingTotal(from: values)
    }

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
    /// Takes plain `[Double]` rather than `[HistoryPoint]` — this only
    /// ever needs each point's value, not its timestamp (the points are
    /// already sorted ascending by time by whichever fetch produced
    /// them), so it stays usable from a client (like watchOS's) that
    /// doesn't have a `HistoryPoint` type of its own.
    ///
    /// - Parameter valuesAscending: Raw "4213" values, in SenseCAP's own
    ///   unit (mm), sorted ascending by the time each was recorded —
    ///   e.g. `history.map(\.value)` for `history` as returned by
    ///   `SenseCAPClient.fetchHistory(measurementID:range:)`.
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
