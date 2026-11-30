using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for <see cref="DerivedValues"/> — mirrors DerivedValuesTests.swift (NWS tables, FAO-56 examples 8 and 18-style values).</summary>
[TestClass]
public class DerivedValuesTests
{
    /// <summary>90 °F at 70% reads 106 °F on the NWS chart; undefined below 80 °F.</summary>
    [TestMethod]
    public void HeatIndex()
    {
        Assert.AreEqual(106, DerivedValues.HeatIndexC(32.22, 70)!.Value * 9 / 5 + 32, 1);
        Assert.IsNull(DerivedValues.HeatIndexC(25, 90));
        Assert.IsNull(DerivedValues.HeatIndexC(null, 50));
    }

    /// <summary>20 °F with 15 mph reads 6 °F on the NWS chart; undefined when warm or calm.</summary>
    [TestMethod]
    public void WindChill()
    {
        Assert.AreEqual(6, DerivedValues.WindChillC(-6.67, 15 / 2.236936)!.Value * 9 / 5 + 32, 1);
        Assert.IsNull(DerivedValues.WindChillC(12, 10));
        Assert.IsNull(DerivedValues.WindChillC(0, 1));
    }

    /// <summary>A 5–15 °C day: 8.33 heating degree days on the 18.33 °C base.</summary>
    [TestMethod]
    public void DegreeDays()
    {
        var (heating, cooling) = DerivedValues.DegreeDays(5, 15);
        Assert.AreEqual(8.333, heating, 0.01);
        Assert.AreEqual(0.0, cooling);
    }

    /// <summary>FAO-56 example 8 (Ra 32.2 at 20°S on 3 Sep), polar night, and a Hargreaves ET₀ of about 5 mm/day.</summary>
    [TestMethod]
    public void RadiationAndET0()
    {
        Assert.AreEqual(32.2, DerivedValues.ExtraterrestrialRadiation(-20, 246), 0.1);
        Assert.AreEqual(0.0, DerivedValues.ExtraterrestrialRadiation(80, 355));
        Assert.AreEqual(5.0, DerivedValues.HargreavesET0(14.8, 26.6, 45.72, 196), 0.1);
    }
}
