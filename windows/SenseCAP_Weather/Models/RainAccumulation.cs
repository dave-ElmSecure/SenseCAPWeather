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
}
