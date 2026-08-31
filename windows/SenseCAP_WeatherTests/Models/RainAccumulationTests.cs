using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>
/// Tests for RainAccumulation.RollingTotal (Models/RainAccumulation.cs):
/// delta-summing across a series of raw Rain Accumulation history values,
/// station-reset handling, and the never-negative guarantee.
/// </summary>
[TestClass]
public sealed class RainAccumulationTests
{
    /// <summary>The total must be the sum of each consecutive (non-negative) increase in the series.</summary>
    [TestMethod]
    public void SumsPositiveDeltas()
    {
        Assert.AreEqual(5.0, RainAccumulation.RollingTotal([100, 102.5, 105]));
    }

    /// <summary>Consecutive equal values must contribute a zero delta.</summary>
    [TestMethod]
    public void UnchangedValuesAddNothing()
    {
        Assert.AreEqual(0.0, RainAccumulation.RollingTotal([50, 50]));
    }

    /// <summary>A value lower than the one before it (a station counter reset) must add the whole post-reset value, not subtract.</summary>
    [TestMethod]
    public void DropIsTreatedAsStationResetNotNegativeDelta()
    {
        Assert.AreEqual(23.0, RainAccumulation.RollingTotal([100, 120, 3]));
    }

    /// <summary>With zero or one point, there's no delta to compute yet, so the total must be 0.</summary>
    [TestMethod]
    public void FewerThanTwoPointsReturnsZero()
    {
        Assert.AreEqual(0.0, RainAccumulation.RollingTotal([]));
        Assert.AreEqual(0.0, RainAccumulation.RollingTotal([42]));
    }

    /// <summary>The total must never be negative, however the series behaves.</summary>
    [TestMethod]
    public void ResultIsNeverNegative()
    {
        Assert.IsTrue(RainAccumulation.RollingTotal([0, 0]) >= 0.0);
    }
}
