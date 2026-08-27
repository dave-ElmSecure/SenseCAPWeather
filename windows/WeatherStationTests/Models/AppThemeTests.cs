using Microsoft.VisualStudio.TestTools.UnitTesting;
using WeatherStation.Models;

namespace WeatherStationTests.Models;

/// <summary>Tests for AppTheme (Models/AppTheme.cs): display labels and case completeness.</summary>
[TestClass]
public sealed class AppThemeTests
{
    /// <summary>Each case's Label() must match its expected human-readable name.</summary>
    [TestMethod]
    public void Labels()
    {
        Assert.AreEqual("System", AppTheme.System.Label());
        Assert.AreEqual("Light", AppTheme.Light.Label());
        Assert.AreEqual("Dark", AppTheme.Dark.Label());
    }

    /// <summary>AppThemeExtensions.All must contain exactly the three expected theme cases.</summary>
    [TestMethod]
    public void AllCasesArePresent()
    {
        CollectionAssert.AreEquivalent(new[] { AppTheme.System, AppTheme.Light, AppTheme.Dark }, AppThemeExtensions.All.ToArray());
    }
}
