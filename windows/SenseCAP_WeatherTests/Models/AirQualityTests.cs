using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for AQIRisk (Models/AirQuality.cs): EPA tier boundary classification and severity mapping.</summary>
[TestClass]
public sealed class AQIRiskTests
{
    /// <summary>AQI 0-50 must classify as Good.</summary>
    [TestMethod]
    public void GoodTier()
    {
        Assert.AreEqual(AQIRisk.Good, AQIRiskExtensions.Tier(0));
        Assert.AreEqual(AQIRisk.Good, AQIRiskExtensions.Tier(50));
    }

    /// <summary>AQI 51-100 must classify as Moderate.</summary>
    [TestMethod]
    public void ModerateTier()
    {
        Assert.AreEqual(AQIRisk.Moderate, AQIRiskExtensions.Tier(51));
        Assert.AreEqual(AQIRisk.Moderate, AQIRiskExtensions.Tier(100));
    }

    /// <summary>AQI 101-150 must classify as UnhealthySensitive.</summary>
    [TestMethod]
    public void UnhealthyForSensitiveGroupsTier()
    {
        Assert.AreEqual(AQIRisk.UnhealthySensitive, AQIRiskExtensions.Tier(101));
    }

    /// <summary>AQI 151-200 must classify as Unhealthy.</summary>
    [TestMethod]
    public void UnhealthyTier()
    {
        Assert.AreEqual(AQIRisk.Unhealthy, AQIRiskExtensions.Tier(151));
    }

    /// <summary>AQI 201-300 must classify as VeryUnhealthy.</summary>
    [TestMethod]
    public void VeryUnhealthyTier()
    {
        Assert.AreEqual(AQIRisk.VeryUnhealthy, AQIRiskExtensions.Tier(201));
    }

    /// <summary>AQI above 300 must classify as Hazardous.</summary>
    [TestMethod]
    public void HazardousBeyondAllTiers()
    {
        Assert.AreEqual(AQIRisk.Hazardous, AQIRiskExtensions.Tier(301));
        Assert.AreEqual(AQIRisk.Hazardous, AQIRiskExtensions.Tier(500));
    }

    /// <summary>Each AQIRisk case must map to its documented Severity badge tier.</summary>
    [TestMethod]
    public void SeverityMapping()
    {
        Assert.AreEqual(Severity.Good, AQIRisk.Good.SeverityFor());
        Assert.AreEqual(Severity.Warning, AQIRisk.Moderate.SeverityFor());
        Assert.AreEqual(Severity.Serious, AQIRisk.UnhealthySensitive.SeverityFor());
        Assert.AreEqual(Severity.Critical, AQIRisk.Unhealthy.SeverityFor());
        Assert.AreEqual(Severity.Critical, AQIRisk.VeryUnhealthy.SeverityFor());
        Assert.AreEqual(Severity.Critical, AQIRisk.Hazardous.SeverityFor());
    }
}

/// <summary>
/// Tests for AQIForecast (Models/AirQuality.cs): nearest-hourly-AQI lookup
/// (exact match, within/outside tolerance), the empty fallback value, and
/// daily-max lookup/date-key formatting.
/// </summary>
[TestClass]
public sealed class AQIForecastTests
{
    /// <summary>A timestamp present exactly in Hourly must return that entry's value directly.</summary>
    [TestMethod]
    public void NearestHourlyExactMatch()
    {
        var forecast = new AQIForecast(new Dictionary<long, int> { [1_000] = 5 }, new Dictionary<string, int>());
        var date = DateTimeOffset.FromUnixTimeMilliseconds(1_000);
        Assert.AreEqual(5, forecast.NearestHourlyAqi(date));
    }

    /// <summary>A timestamp within tolerance of an available hour must return that hour's value.</summary>
    [TestMethod]
    public void NearestHourlyWithinTolerance()
    {
        var forecast = new AQIForecast(
            new Dictionary<long, int> { [1_000] = 5, [10_000_000] = 9 }, new Dictionary<string, int>());
        var date = DateTimeOffset.FromUnixTimeMilliseconds(61_000); // 1000ms + 60s
        Assert.AreEqual(5, forecast.NearestHourlyAqi(date, TimeSpan.FromMinutes(30)));
    }

    /// <summary>A timestamp farther than the tolerance from any available hour must return null.</summary>
    [TestMethod]
    public void NearestHourlyOutsideToleranceReturnsNull()
    {
        var forecast = new AQIForecast(new Dictionary<long, int> { [1_000] = 5 }, new Dictionary<string, int>());
        var date = DateTimeOffset.FromUnixTimeMilliseconds(3_600_000);
        Assert.IsNull(forecast.NearestHourlyAqi(date, TimeSpan.FromMilliseconds(100)));
    }

    /// <summary>AQIForecast.Empty must have both Hourly and Daily dictionaries empty.</summary>
    [TestMethod]
    public void EmptyForecastIsEmpty()
    {
        Assert.AreEqual(0, AQIForecast.Empty.Hourly.Count);
        Assert.AreEqual(0, AQIForecast.Empty.Daily.Count);
    }

    /// <summary>DailyAqi(for:) must find the max-AQI entry keyed by the matching date-key.</summary>
    [TestMethod]
    public void DailyAqiLookup()
    {
        var utc = TimeZoneInfo.Utc;
        var key = AQIForecast.DateKey(DateTimeOffset.FromUnixTimeSeconds(0), utc);
        var forecast = new AQIForecast(new Dictionary<long, int>(), new Dictionary<string, int> { [key] = 42 });
        Assert.AreEqual(42, forecast.DailyAqi(DateTimeOffset.FromUnixTimeSeconds(0), utc));
    }

    /// <summary>DateKey(for:timeZone:) must format the Unix epoch as "1970-01-01" in UTC.</summary>
    [TestMethod]
    public void DateKeyFormat()
    {
        var key = AQIForecast.DateKey(DateTimeOffset.FromUnixTimeSeconds(0), TimeZoneInfo.Utc);
        Assert.AreEqual("1970-01-01", key);
    }
}
