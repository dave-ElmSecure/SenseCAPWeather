namespace SenseCAP_Weather.Models;

/// <summary>
/// A single "latest telemetry" reading, ready to display on a tile.
/// </summary>
/// <param name="MeasurementID">SenseCAP measurement_id string (e.g. "4097" for Air Temperature).</param>
/// <param name="Label">Human-readable label for this measurement (e.g. "Air Temperature").</param>
/// <param name="Unit">SenseCAP's own unit string for the raw <paramref name="Value"/> (e.g. "°C").</param>
/// <param name="Value">The raw measurement value, in SenseCAP's own unit.</param>
/// <param name="Time">When this reading was taken.</param>
public sealed record Reading(string MeasurementID, string Label, string Unit, double Value, DateTimeOffset Time);

/// <summary>
/// One point on a history chart, in SenseCAP's own raw unit — converted to
/// the user's currently-selected display unit at render time (see
/// Views/HistoryChartWindow.xaml.cs), rather than baked in at fetch time, so
/// changing a unit preference while a chart is already loaded updates it
/// immediately with no re-fetch.
/// </summary>
/// <param name="Date">When this point was recorded.</param>
/// <param name="Value">The raw value at <paramref name="Date"/>, in SenseCAP's own unit.</param>
public sealed record HistoryPoint(DateTimeOffset Date, double Value);

/// <summary>
/// Preset history ranges — mirrors HISTORY_RANGES in
/// apache/cgi-bin/_weather_readings.py (same span/limit values), so the app
/// and the web dashboard request comparable amounts of data.
/// </summary>
public enum HistoryRange
{
    /// <summary>Last 24 hours.</summary>
    Day,
    /// <summary>Last 7 days.</summary>
    Week,
    /// <summary>Last 30 days.</summary>
    Month,
}

/// <summary>Extension helpers for <see cref="HistoryRange"/> — the C# stand-in for the Swift enum's computed properties.</summary>
public static class HistoryRangeExtensions
{
    /// <summary>Human-readable label shown on the range-selector control.</summary>
    public static string Label(this HistoryRange range) => range switch
    {
        HistoryRange.Day => "24 Hours",
        HistoryRange.Week => "1 Week",
        HistoryRange.Month => "1 Month",
        _ => throw new ArgumentOutOfRangeException(nameof(range)),
    };

    /// <summary>Length of the lookback window, ending "now."</summary>
    public static TimeSpan Span(this HistoryRange range) => range switch
    {
        HistoryRange.Day => TimeSpan.FromHours(24),
        HistoryRange.Week => TimeSpan.FromDays(7),
        HistoryRange.Month => TimeSpan.FromDays(30),
        _ => throw new ArgumentOutOfRangeException(nameof(range)),
    };

    /// <summary>Safety cap on returned records — see the comment on HISTORY_RANGES in _weather_readings.py for why this exists.</summary>
    public static int Limit(this HistoryRange range) => range switch
    {
        HistoryRange.Day => 600,
        HistoryRange.Week => 3000,
        HistoryRange.Month => 6000,
        _ => throw new ArgumentOutOfRangeException(nameof(range)),
    };

    /// <summary>Every preset range, in display order — the Windows equivalent of Swift's <c>CaseIterable</c>.</summary>
    public static readonly IReadOnlyList<HistoryRange> All = [HistoryRange.Day, HistoryRange.Week, HistoryRange.Month];
}
