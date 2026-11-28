using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for <see cref="Trend"/> — mirrors macos/'s TrendTests.swift.</summary>
[TestClass]
public class TrendTests
{
    /// <summary>A base time for synthetic histories.</summary>
    private static readonly DateTimeOffset T0 = DateTimeOffset.FromUnixTimeSeconds(1_800_000_000);

    /// <summary>Readings every 30 minutes for <paramref name="hours"/> hours, valued by index.</summary>
    private static List<HistoryPoint> Series(int hours) =>
        Enumerable.Range(0, hours * 2 + 1).Select(i => new HistoryPoint(T0.AddMinutes(30 * i), i)).ToList();

    /// <summary>The trend compares the newest reading with the one 3 hours earlier.</summary>
    [TestMethod]
    public void UsesReadingThreeHoursBeforeNewest() =>
        Assert.AreEqual(new ValueTrend(6, 12), Trend.From(Series(6)));

    /// <summary>Too little history: no trend.</summary>
    [TestMethod]
    public void NoTrendWithoutEnoughHistory()
    {
        Assert.IsNull(Trend.From(Series(2)));
        Assert.IsNull(Trend.From(new List<HistoryPoint>()));
    }

    /// <summary>A reading up to 45 minutes off the 3-hour mark counts; further off doesn't.</summary>
    [TestMethod]
    public void ToleranceAroundThreeHourMark()
    {
        var newest = new HistoryPoint(T0.AddHours(4), 10);
        Assert.AreEqual(new ValueTrend(7, 10), Trend.From([new HistoryPoint(T0.AddHours(4).AddMinutes(-220), 7), newest]));
        Assert.IsNull(Trend.From([new HistoryPoint(T0.AddHours(4).AddMinutes(-230), 7), newest]));
    }

    /// <summary>Changes under the steady threshold read as steady.</summary>
    [TestMethod]
    public void DirectionUsesSteadyThresholds()
    {
        Assert.AreEqual(TrendDirection.Steady, Trend.Direction(new ValueTrend(101_000, 101_050), "4101"));
        Assert.AreEqual(TrendDirection.Rising, Trend.Direction(new ValueTrend(101_000, 101_200), "4101"));
        Assert.AreEqual(TrendDirection.Falling, Trend.Direction(new ValueTrend(20, 19.2), "4097"));
        Assert.AreEqual(TrendDirection.Steady, Trend.Direction(new ValueTrend(20, 20.3), "4097"));
    }

    /// <summary>Both ends convert before subtracting (no +32 offset), with 2 decimals for inHg.</summary>
    [TestMethod]
    public void DisplayStringConvertsUnits()
    {
        var prefs = new UnitPreferences(TemperatureUnit.Fahrenheit, PressureUnit.HPa, SpeedUnit.Knots);
        Assert.AreEqual("+1.2 hPa in 3h", Trend.DisplayString(new ValueTrend(101_000, 101_120), "4101", "Pa", prefs));
        Assert.AreEqual("−3.6 °F in 3h", Trend.DisplayString(new ValueTrend(20, 18), "4097", "°C", prefs));
        var inHg = new UnitPreferences(TemperatureUnit.Celsius, PressureUnit.InHg, SpeedUnit.Knots);
        Assert.AreEqual("0.00 inHg in 3h", Trend.DisplayString(new ValueTrend(101_325, 101_325), "4101", "Pa", inHg));
    }
}
