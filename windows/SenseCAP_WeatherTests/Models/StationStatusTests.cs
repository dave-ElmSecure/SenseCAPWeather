using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for <see cref="StationHealth"/> and <see cref="SenseCAPClient.ParseStationStatus"/> — mirrors macos/'s StationStatusTests.swift.</summary>
[TestClass]
public class StationStatusTests
{
    private static readonly DateTimeOffset Now = DateTimeOffset.FromUnixTimeSeconds(1_800_000_000);
    private static readonly StationStatus Healthy = new(true, false, 100, 5);

    /// <summary>Fresh readings from a healthy station: no warnings.</summary>
    [TestMethod]
    public void NoWarningsWhenHealthy() =>
        Assert.AreEqual(0, StationHealth.Warnings(Now.AddMinutes(-10), Healthy, Now).Count);

    /// <summary>Readings older than 30 minutes warn, even with no status known.</summary>
    [TestMethod]
    public void StaleWarning()
    {
        var latest = Now.AddMinutes(-31);
        CollectionAssert.AreEqual(new[] { new StationWarning(StationWarningKind.Stale, Since: latest) },
            StationHealth.Warnings(latest, null, Now));
    }

    /// <summary>A station reporting every 20 minutes gets three intervals of grace.</summary>
    [TestMethod]
    public void StaleThresholdFollowsReportInterval()
    {
        var slow = new StationStatus(true, false, null, 20);
        Assert.AreEqual(TimeSpan.FromHours(1), StationHealth.StaleThreshold(slow));
        Assert.AreEqual(0, StationHealth.Warnings(Now.AddMinutes(-45), slow, Now).Count);
    }

    /// <summary>Offline and low battery are reported; offline only when not already stale.</summary>
    [TestMethod]
    public void OfflineAndBatteryWarnings()
    {
        var bad = new StationStatus(false, true, 12, 5);
        CollectionAssert.AreEqual(
            new[] { new StationWarning(StationWarningKind.Offline), new StationWarning(StationWarningKind.BatteryLow, BatteryPercent: 12) },
            StationHealth.Warnings(Now, bad, Now));
        var latest = Now.AddHours(-1);
        CollectionAssert.AreEqual(
            new[] { new StationWarning(StationWarningKind.Stale, Since: latest), new StationWarning(StationWarningKind.BatteryLow, BatteryPercent: 12) },
            StationHealth.Warnings(latest, bad, Now));
    }

    /// <summary>The real response shape parses; -1 frequency means unknown; no device entry throws.</summary>
    [TestMethod]
    public void ParseStationStatus()
    {
        var json = """{"code":"0","data":[{"device_eui":"X","online_status":1,"battery_status":1,"battery_digit":100,"report_frequency":5}]}""";
        Assert.AreEqual(Healthy, SenseCAPClient.ParseStationStatus(Encoding.UTF8.GetBytes(json)));
        var low = """{"code":"0","data":[{"online_status":0,"battery_status":0,"battery_digit":9,"report_frequency":-1}]}""";
        Assert.AreEqual(new StationStatus(false, true, 9, null), SenseCAPClient.ParseStationStatus(Encoding.UTF8.GetBytes(low)));
        Assert.ThrowsException<SenseCAPException>(() => SenseCAPClient.ParseStationStatus(Encoding.UTF8.GetBytes("""{"code":"0","data":[]}""")));
    }
}
