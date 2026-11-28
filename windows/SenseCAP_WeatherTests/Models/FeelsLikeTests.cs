using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for <see cref="FeelsLike"/> — mirrors macos/'s FeelsLikeTests.swift (expected values computed independently from the NWS formulas).</summary>
[TestClass]
public class FeelsLikeTests
{
    /// <summary>Cold and windy: wind chill.</summary>
    [TestMethod]
    public void WindChill() => Assert.AreEqual(-20.3, FeelsLike.TemperatureC(-10, 80, 10));

    /// <summary>Hot: heat index, including the low-humidity adjustment.</summary>
    [TestMethod]
    public void HeatIndex()
    {
        Assert.AreEqual(40.7, FeelsLike.TemperatureC(35, 50, 1));
        Assert.AreEqual(40.8, FeelsLike.TemperatureC(30, 90, 2));
        Assert.AreEqual(36.7, FeelsLike.TemperatureC(40, 10, 1));
    }

    /// <summary>Mild weather, too little wind, or missing data: no line.</summary>
    [TestMethod]
    public void NotApplicable()
    {
        Assert.IsNull(FeelsLike.TemperatureC(20, 50, 5));
        Assert.IsNull(FeelsLike.TemperatureC(5, 90, 0.5));
        Assert.IsNull(FeelsLike.TemperatureC(35, null, 1));
        Assert.IsNull(FeelsLike.TemperatureC(-10, 80, null));
    }
}
