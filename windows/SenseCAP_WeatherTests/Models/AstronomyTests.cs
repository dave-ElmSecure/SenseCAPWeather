using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for <see cref="Astronomy"/> — mirrors AstronomyTests.swift (sunrise/sunset reference times from the US Naval Observatory; phase times from published almanacs).</summary>
[TestClass]
public class AstronomyTests
{
    /// <summary>Seattle's time zone (IANA ids resolve on Windows under .NET 6+).</summary>
    private static readonly TimeZoneInfo Seattle = TimeZoneInfo.FindSystemTimeZoneById("America/Los_Angeles");

    /// <summary>Local noon on a date in a zone.</summary>
    private static DateTimeOffset Noon(int y, int m, int d, TimeZoneInfo zone)
    {
        var local = new DateTime(y, m, d, 12, 0, 0);
        return new DateTimeOffset(local, zone.GetUtcOffset(local));
    }

    /// <summary>Minutes after local midnight.</summary>
    private static double Minutes(DateTimeOffset? moment, TimeZoneInfo zone) => TimeZoneInfo.ConvertTime(moment!.Value, zone).TimeOfDay.TotalMinutes;

    /// <summary>Seattle on the 2026 June solstice: sunrise 5:11, sunset 21:11 PDT (±3 min).</summary>
    [TestMethod]
    public void SeattleSummerSolstice()
    {
        var s = Astronomy.Summary(47.6062, -122.3321, Noon(2026, 6, 21, Seattle), Seattle);
        Assert.AreEqual(5 * 60 + 11, Minutes(s.Sun.Rise, Seattle), 3);
        Assert.AreEqual(21 * 60 + 11, Minutes(s.Sun.Set, Seattle), 3);
    }

    /// <summary>Svalbard: midnight sun in June, polar night in December.</summary>
    [TestMethod]
    public void PolarDayAndNight()
    {
        var summer = Astronomy.Summary(78.2, 15.6, Noon(2026, 6, 21, TimeZoneInfo.Utc), TimeZoneInfo.Utc);
        Assert.IsTrue(summer.Sun.UpAllDay);
        Assert.AreEqual(86400.0, summer.DayLengthSeconds);
        var winter = Astronomy.Summary(78.2, 15.6, Noon(2026, 12, 21, TimeZoneInfo.Utc), TimeZoneInfo.Utc);
        Assert.IsTrue(winter.Sun.DownAllDay);
        Assert.AreEqual(0.0, winter.DayLengthSeconds);
    }

    /// <summary>The 2024-04-23 full moon and 2024-04-08 new moon, and finding the full moon from two weeks before.</summary>
    [TestMethod]
    public void Phases()
    {
        var full = Astronomy.PhaseAt(DateTimeOffset.FromUnixTimeSeconds(1713916140));
        Assert.AreEqual("Full Moon", full.Name);
        Assert.IsTrue(full.Illumination > 0.99);
        var newMoon = Astronomy.PhaseAt(DateTimeOffset.FromUnixTimeSeconds(1712600460));
        Assert.AreEqual("New Moon", newMoon.Name);
        Assert.IsTrue(newMoon.Illumination < 0.01);
        var next = Astronomy.NextPhase(DateTimeOffset.FromUnixTimeSeconds(1712707200), 180);
        Assert.AreEqual(1713916140, next.ToUnixTimeSeconds(), 3600);
    }

    /// <summary>A full moon rises within an hour of sunset.</summary>
    [TestMethod]
    public void FullMoonRisesAtSunset()
    {
        var s = Astronomy.Summary(47.6062, -122.3321, Noon(2024, 4, 23, Seattle), Seattle);
        Assert.IsTrue(Math.Abs((s.Moon.Rise!.Value - s.Sun.Set!.Value).TotalSeconds) < 3600);
    }
}
