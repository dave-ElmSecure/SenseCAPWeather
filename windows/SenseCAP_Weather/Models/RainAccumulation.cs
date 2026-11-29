namespace SenseCAP_Weather.Models;

/// <summary>
/// Turns SenseCAP's Rain Accumulation measurement (<c>4213</c>) — a
/// running total <i>since the station was last reset</i>, not scoped to
/// any particular window — into a rolling 24-hour total for display.
/// Mirrors apache/cgi-bin/_weather_readings.py's
/// <c>rolling_rain_total_mm()</c>/<c>RAIN_ACCUMULATION_MEASUREMENT_ID</c>
/// (see that module's doc comments for the full reasoning) and the
/// equivalent daemon-side trackers
/// (<c>daemons/publishers/weather_underground/src/daily_rain_tracker.py</c>,
/// <c>daemons/publishers/cwop/src/rain_tracker.py</c>) — same
/// delta-summing idea, reimplemented independently here per this
/// codebase's usual "duplicate rather than share" approach between
/// platform targets (see the root CLAUDE.md's "Architecture").
///
/// Unlike those daemons — long-running background processes that see one
/// new reading at a time and so need to persist a running total across
/// restarts — this is a plain client that re-fetches the last 24 hours of
/// history from SenseCAP on every refresh
/// (<see cref="Networking.SenseCAPClient.FetchHistoryAsync"/>), so there
/// is no local state to persist: <see cref="RollingTotal"/> is a pure
/// function computed fresh from whatever series of values its caller
/// supplies.
/// </summary>
public static class RainAccumulation
{
    /// <summary>SenseCAP measurement_id for Rain Accumulation.</summary>
    public const string MeasurementID = "4213";

    /// <summary>
    /// Width of the trailing window each point of a Rain Accumulation
    /// <i>chart</i> covers: 24 hours. Matches the window
    /// <see cref="RollingTotal"/> is used for on the dashboard tile, so the
    /// newest point on any of the chart's ranges is the same figure the
    /// "Rain (Last 24h)" tile shows.
    /// </summary>
    public static readonly TimeSpan TrailingWindow = TimeSpan.FromHours(24);

    /// <summary>
    /// Re-expresses an ascending series of raw Rain Accumulation readings as
    /// a <i>trailing-window</i> rainfall series: each point's value is the
    /// rain that fell in the 24 hours ending at that point's own time.
    /// </summary>
    /// <remarks>
    /// Exists because SenseCAP reports "4213" as a running total since the
    /// station was last reset, so plotting it raw — the way every other
    /// measurement is plotted — draws a line that only ever climbs, at a
    /// magnitude and baseline unrelated to the "Rain (Last 24h)" tile the
    /// chart was opened from. Plotted this way every point answers the same
    /// question the tile does, just asked at that point's own moment rather
    /// than at "now", and the newest point equals the tile's own figure.
    ///
    /// Each point's total is computed against a reset-safe running
    /// cumulative (the same per-reading delta rule as
    /// <see cref="RollingTotal"/>, including its treatment of a mid-window
    /// station reset) rather than by subtracting two raw readings directly —
    /// a raw subtraction across a reset would report <i>negative</i>
    /// rainfall.
    ///
    /// <paramref name="pointsAscending"/> is expected to reach a full
    /// <paramref name="window"/> back before
    /// <paramref name="displayStart"/>, so the leftmost plotted point
    /// already has a complete window behind it — that's why the caller
    /// fetches more history than it draws. Where that lead-in isn't
    /// available anyway (a station newer than the window, say), the total is
    /// computed from whatever history there is, which under-reports rather
    /// than failing. Mirrors <c>RainAccumulation.trailingTotals</c> in
    /// ios/SenseCAP_Weather/Models/RainAccumulation.swift.
    /// </remarks>
    /// <param name="pointsAscending">
    /// Raw "4213" points, in SenseCAP's own unit (mm), sorted ascending by
    /// time — i.e. what
    /// <see cref="Networking.SenseCAPClient.FetchHistoryAsync"/> returns.
    /// </param>
    /// <param name="displayStart">
    /// Points earlier than this are used only as lead-in for later points'
    /// windows, and are not returned.
    /// </param>
    /// <param name="window">
    /// Width of the trailing window each point covers; must be &gt; 0.
    /// Defaults to <see cref="TrailingWindow"/> (24 hours) when null.
    /// </param>
    /// <returns>
    /// One point per input point at or after
    /// <paramref name="displayStart"/>, in the same order, each carrying its
    /// trailing-window total in millimeters (always &gt;= 0). Empty if no
    /// input point is that recent.
    /// </returns>
    public static IReadOnlyList<HistoryPoint> TrailingTotals(
        IReadOnlyList<HistoryPoint> pointsAscending, DateTimeOffset displayStart, TimeSpan? window = null)
    {
        var windowSpan = window ?? TrailingWindow;

        // Pass 1: a monotonically non-decreasing "rain so far" figure for
        // each reading, summing only non-negative deltas — the series a
        // window total can safely be taken as a difference of.
        var cumulative = new double[pointsAscending.Count];
        var runningTotal = 0.0;
        double? previousValue = null;
        for (var i = 0; i < pointsAscending.Count; i++)
        {
            var value = pointsAscending[i].Value;
            if (previousValue is { } previous)
            {
                runningTotal += Math.Max(0, value >= previous ? value - previous : value);
            }
            cumulative[i] = runningTotal;
            previousValue = value;
        }

        // Pass 2: each point's total is its own cumulative minus the
        // cumulative at the first reading inside its window — the same
        // baseline RollingTotal effectively uses (the earliest reading in a
        // window contributes nothing to that window's total), which is what
        // makes the newest point here equal the tile's figure exactly. Rain
        // that fell between the last reading before the window and the first
        // one inside it is therefore left out rather than counted whole.
        // windowIndex only ever moves forward, so this stays O(n) overall
        // rather than searching back from every point.
        var totals = new List<HistoryPoint>();
        var windowIndex = 0;
        for (var i = 0; i < pointsAscending.Count; i++)
        {
            var point = pointsAscending[i];
            var windowStart = point.Date - windowSpan;
            while (windowIndex < i && pointsAscending[windowIndex].Date < windowStart)
            {
                windowIndex++;
            }
            // windowIndex == 0 with history that doesn't reach a full window
            // back means a baseline of 0 — see this method's remarks.
            if (point.Date < displayStart)
            {
                continue;
            }
            totals.Add(new HistoryPoint(point.Date, Math.Max(0, cumulative[i] - cumulative[windowIndex])));
        }
        return totals;
    }

    /// <summary>
    /// Sums the rain that fell across an ascending series of raw Rain
    /// Accumulation readings.
    /// </summary>
    /// <remarks>
    /// Sums only the (non-negative) increase between each consecutive
    /// value. If the raw counter is ever found to be <i>lower</i> than
    /// the value before it, that means the station's own counter was
    /// reset independently (a reboot or a manual reset) sometime between
    /// those two readings — there's no way to know exactly how much rain
    /// fell in the gap right around that reset, so the whole post-reset
    /// reading is counted as new rain rather than lost (best-effort, same
    /// spirit as the daemon-side trackers' identical caveat).
    ///
    /// Takes plain values rather than <see cref="HistoryPoint"/>s — this
    /// only ever needs each point's value, not its timestamp, as long as
    /// the caller already sorted them ascending by time (which
    /// <see cref="Networking.SenseCAPClient.FetchHistoryAsync"/> already does).
    /// </remarks>
    /// <param name="valuesAscending">
    /// Raw "4213" values, in SenseCAP's own unit (mm), sorted ascending by
    /// the time each was recorded — e.g. <c>history.Select(p =&gt; p.Value)</c>
    /// for <c>history</c> as returned by
    /// <see cref="Networking.SenseCAPClient.FetchHistoryAsync"/>.
    /// </param>
    /// <returns>
    /// Total rain across the series, in millimeters, always &gt;= 0 —
    /// including when <paramref name="valuesAscending"/> has fewer than
    /// two entries (nothing to compute a delta from yet).
    /// </returns>
    public static double RollingTotal(IEnumerable<double> valuesAscending)
    {
        var total = 0.0;
        double? previousValue = null;
        foreach (var value in valuesAscending)
        {
            if (previousValue is { } previous)
            {
                var delta = value >= previous ? value - previous : value;
                total += Math.Max(0, delta);
            }
            previousValue = value;
        }
        return Math.Max(0, total);
    }

    /// <summary>
    /// The rain that fell during one stretch of time — the figure a Rain
    /// Accumulation history chart shows as "Total" for whatever it's
    /// currently displaying (the whole selected range, or the zoomed-in
    /// window), recomputed on every zoom/scroll. Mirrors
    /// RainAccumulation.swift's <c>total(from:in:)</c>.
    /// </summary>
    /// <remarks>
    /// Applies <see cref="RollingTotal"/> to just the raw readings inside
    /// the window, so it follows the same rules as the dashboard tile: only
    /// non-negative increases between consecutive readings count, a station
    /// reset counts its whole post-reset reading as new rain, and the first
    /// reading inside the window is the baseline. That's also why this needs
    /// the <i>raw</i> series rather than the trailing 24-hour totals the
    /// chart plots: those overlap, so no combination of them gives the rain
    /// in an arbitrary window.
    /// </remarks>
    /// <param name="pointsAscending">Raw "4213" points, in SenseCAP's own unit (mm), sorted ascending by time — may include the chart's lead-in history from before the window, which is simply ignored.</param>
    /// <param name="start">Start of the window to total, inclusive.</param>
    /// <param name="end">End of the window to total, inclusive; expected to be &gt;= <paramref name="start"/>.</param>
    /// <returns>Millimeters of rain that fell during the window, always &gt;= 0; null if no reading falls inside it at all (nothing to measure from — e.g. zoomed into a gap in the data), and 0 if exactly one does.</returns>
    public static double? Total(IEnumerable<HistoryPoint> pointsAscending, DateTimeOffset start, DateTimeOffset end)
    {
        var values = pointsAscending.Where(p => p.Date >= start && p.Date <= end).Select(p => p.Value).ToList();
        return values.Count == 0 ? null : RollingTotal(values);
    }
}
