using System.Globalization;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Models;

/// <summary>How a measurement changed over the last <see cref="Trend.Window"/>, in SenseCAP's raw unit. Converted for display at render time (see <see cref="Trend.DisplayString"/>), like <see cref="Reading.Value"/>. Port of Trend.swift's <c>ValueTrend</c>.</summary>
/// <param name="From">The reading closest to <see cref="Trend.Window"/> before the newest one (raw unit).</param>
/// <param name="To">The newest reading (raw unit).</param>
public sealed record ValueTrend(double From, double To);

/// <summary>Which way a trend points, for its arrow.</summary>
public enum TrendDirection
{
    /// <summary>Up by at least the measurement's steady threshold.</summary>
    Rising,
    /// <summary>Down by at least the measurement's steady threshold.</summary>
    Falling,
    /// <summary>Changed by less than the steady threshold either way.</summary>
    Steady,
}

/// <summary>What the dashboard tiles derive from the last 24 hours of history — see <see cref="Networking.SenseCAPClient.FetchDailySummaryAsync"/>. All values in raw units.</summary>
/// <param name="Extremes">Each measurement's 24-hour low/high, keyed by measurement_id.</param>
/// <param name="Trends">The 3-hour trend for each measurement in <see cref="Trend.SteadyThresholds"/> that had enough history, keyed by measurement_id.</param>
public sealed record DailySummary(Dictionary<string, ValueRange> Extremes, Dictionary<string, ValueTrend> Trends)
{
    /// <summary>Every measurement's raw readings over the 24 hours, ascending, keyed by measurement_id — for the Wind Rose and today's Records line.</summary>
    public Dictionary<string, List<HistoryPoint>> Series { get; set; } = [];
}

/// <summary>
/// The 3-hour trend shown on the Temperature and Barometric Pressure
/// tiles (e.g. "↗ +1.2 hPa in 3h"). Three hours is the standard barometric
/// "pressure tendency" window. Computed from the same all-measurements
/// 24-hour history the low/high line already downloads. A line-for-line
/// port of macos/'s <c>Trend.swift</c>.
/// </summary>
public static class Trend
{
    /// <summary>The trend window — 3 hours. Fixed; not user-configurable.</summary>
    public static readonly TimeSpan Window = TimeSpan.FromHours(3);

    /// <summary>How far the reading used as the window's start may be from exactly <see cref="Window"/> before the newest one — 45 minutes, so a few missed ~5-minute reports don't hide the trend, but a gap of hours doesn't pass a 6-hour change off as a 3-hour one.</summary>
    public static readonly TimeSpan Tolerance = TimeSpan.FromMinutes(45);

    /// <summary>The measurements that get a trend line, and the change (raw unit) below which they read as steady: Temperature 0.5 °C (about 1 °F), Barometric Pressure 70 Pa (0.7 hPa, about 0.02 inHg).</summary>
    public static readonly IReadOnlyDictionary<string, double> SteadyThresholds = new Dictionary<string, double>
    {
        ["4097"] = 0.5,
        ["4101"] = 70,
    };

    /// <summary>Works out the trend over the last <see cref="Window"/> from one measurement's history.</summary>
    /// <param name="pointsAscending">The measurement's readings, ascending by date (any number, any spacing).</param>
    /// <returns>The newest value and the value of the reading closest to <see cref="Window"/> before it, or null if none is within <see cref="Tolerance"/> of that time.</returns>
    public static ValueTrend? From(IReadOnlyList<HistoryPoint> pointsAscending)
    {
        if (pointsAscending.Count == 0)
        {
            return null;
        }
        var newest = pointsAscending[^1];
        var target = newest.Date - Window;
        HistoryPoint? best = null;
        for (var i = 0; i < pointsAscending.Count - 1; i++)
        {
            var point = pointsAscending[i];
            var distance = (point.Date - target).Duration();
            if (distance <= Tolerance && (best is null || distance < (best.Date - target).Duration()))
            {
                best = point;
            }
        }
        return best is null ? null : new ValueTrend(best.Value, newest.Value);
    }

    /// <summary>Classifies a trend against its measurement's steady threshold.</summary>
    /// <param name="trend">The trend, in raw units.</param>
    /// <param name="measurementID">Its measurement; one without a threshold uses 0 (any change counts).</param>
    /// <returns>Rising, Falling, or Steady.</returns>
    public static TrendDirection Direction(ValueTrend trend, string measurementID)
    {
        var change = trend.To - trend.From;
        var threshold = SteadyThresholds.GetValueOrDefault(measurementID);
        if (change == 0 || Math.Abs(change) < threshold)
        {
            return TrendDirection.Steady;
        }
        return change > 0 ? TrendDirection.Rising : TrendDirection.Falling;
    }

    /// <summary>The arrow character for a direction.</summary>
    /// <param name="direction">The direction.</param>
    /// <returns>"↗", "↘", or "→".</returns>
    public static string Arrow(TrendDirection direction) => direction switch
    {
        TrendDirection.Rising => "↗",
        TrendDirection.Falling => "↘",
        _ => "→",
    };

    /// <summary>The trend's text, e.g. "+1.2 hPa in 3h" or "−0.04 inHg in 3h", in the user's units. The change is the difference of the two converted values (so a temperature change has no +32 offset), with two decimals for inHg and one otherwise.</summary>
    /// <param name="trend">The trend, in raw units.</param>
    /// <param name="measurementID">Its measurement ("4097" or "4101").</param>
    /// <param name="unit">SenseCAP's raw unit, used if it has no conversion.</param>
    /// <param name="preferences">The user's display units.</param>
    /// <returns>The signed change, unit, and window.</returns>
    public static string DisplayString(ValueTrend trend, string measurementID, string unit, UnitPreferences preferences)
    {
        var from = ReadingFormatter.ChartValue(measurementID, trend.From, unit, preferences);
        var to = ReadingFormatter.ChartValue(measurementID, trend.To, unit, preferences);
        // Three sections: positive, negative (typographic minus), and zero —
        // the last also catches a change that only rounds to zero.
        var format = to.Unit == "inHg" ? "+0.00;−0.00;0.00" : "+0.0;−0.0;0.0";
        var number = (to.Value - from.Value).ToString(format, CultureInfo.InvariantCulture);
        return Loc.F("{0} in 3h", to.Unit.Length == 0 ? number : $"{number} {to.Unit}");
    }
}
