using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for <see cref="WindRose"/> — mirrors WindRoseTests.swift.</summary>
[TestClass]
public class WindRoseTests
{
    /// <summary>Sector edges (11.24° is N, 11.25° NNE, 359° N), calm, and the top band.</summary>
    [TestMethod]
    public void Binning()
    {
        var rose = new WindRose([(11.24, 1), (11.25, 3), (359, 9), (180, 0.2)]);
        Assert.AreEqual(4, rose.Total);
        Assert.AreEqual(1, rose.Calm);
        Assert.AreEqual(1, rose.Sectors[0][0]);
        Assert.AreEqual(1, rose.Sectors[0][4]);
        Assert.AreEqual(1, rose.Sectors[1][1]);
        Assert.AreEqual(0, rose.PrevailingSector);
    }

    /// <summary>Pairs within 60 s; a speed with no nearby direction is dropped; all-calm has no prevailing sector.</summary>
    [TestMethod]
    public void PairingAndCalm()
    {
        var t0 = DateTimeOffset.FromUnixTimeSeconds(1_700_000_000);
        var directions = new List<HistoryPoint> { new(t0, 90), new(t0.AddSeconds(300), 270) };
        var speeds = new List<HistoryPoint> { new(t0.AddSeconds(10), 5), new(t0.AddSeconds(150), 5), new(t0.AddSeconds(290), 5) };
        var rose = WindRose.FromSeries(directions, speeds);
        Assert.AreEqual(2, rose.Total);
        Assert.AreEqual(1, rose.Sectors[4].Sum());
        Assert.AreEqual(1, rose.Sectors[12].Sum());
        Assert.IsNull(new WindRose([(90, 0.1)]).PrevailingSector);
    }

    /// <summary>A month's rose asks for enough records to cover 5-minute readings (more than the charts' 30-day cap); shorter ranges keep theirs.</summary>
    [TestMethod]
    public void LimitCoversTheRange()
    {
        Assert.AreEqual(HistoryRange.Day.Limit(), WindRose.Limit(HistoryRange.Day));
        Assert.AreEqual(HistoryRange.Week.Limit(), WindRose.Limit(HistoryRange.Week));
        Assert.IsTrue(WindRose.Limit(HistoryRange.Month) >= 30 * 24 * 12);
    }
}
