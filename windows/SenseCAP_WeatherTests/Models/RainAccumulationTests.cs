using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>
/// Tests for Models/RainAccumulation.cs: RollingTotal's delta-summing across
/// a series of raw Rain Accumulation history values, station-reset handling,
/// and the never-negative guarantee — plus TrailingTotals' re-expression of
/// that same raw series as the trailing-window totals the history chart
/// draws.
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

    // ---- TrailingTotals ----

    /// <summary>
    /// The worked example this chart shape was specified with: an accumulator
    /// reading 1, 3, 3, 5, 10, 10, 10, 10, 11, 11, one reading per hour from
    /// <paramref name="start"/>.
    /// </summary>
    /// <param name="start">Time of the first reading; each subsequent reading is an hour later.</param>
    /// <param name="values">Raw accumulator values to build the series from; defaults to the worked example.</param>
    /// <returns>One <see cref="HistoryPoint"/> per value, ascending by time.</returns>
    private static IReadOnlyList<HistoryPoint> ExampleSeries(DateTimeOffset start, double[]? values = null)
    {
        values ??= [1, 3, 3, 5, 10, 10, 10, 10, 11, 11];
        return values.Select((value, index) => new HistoryPoint(start.AddHours(index), value)).ToList();
    }

    /// <summary>Each point must report the rain that fell in the trailing window ending at it.</summary>
    [TestMethod]
    public void EachPointIsItsOwnTrailingWindowTotal()
    {
        var start = DateTimeOffset.UnixEpoch;
        var totals = RainAccumulation.TrailingTotals(
            ExampleSeries(start), start.AddHours(3), TimeSpan.FromHours(3));
        CollectionAssert.AreEqual(
            new[] { 4.0, 7.0, 7.0, 5.0, 0.0, 1.0, 1.0 }, totals.Select(p => p.Value).ToArray());
    }

    /// <summary>Readings before displayStart must count toward later points' windows without being returned themselves.</summary>
    [TestMethod]
    public void LeadInPointsAreUsedButNotReturned()
    {
        var start = DateTimeOffset.UnixEpoch;
        var displayStart = start.AddHours(8);
        var totals = RainAccumulation.TrailingTotals(ExampleSeries(start), displayStart, TimeSpan.FromHours(3));
        Assert.AreEqual(2, totals.Count);
        CollectionAssert.AreEqual(new[] { 1.0, 1.0 }, totals.Select(p => p.Value).ToArray());
    }

    /// <summary>The newest point must equal RollingTotal over that same window — what keeps the chart's last point equal to the tile.</summary>
    [TestMethod]
    public void NewestPointMatchesRollingTotalOverTheSameWindow()
    {
        var start = DateTimeOffset.UnixEpoch;
        var totals = RainAccumulation.TrailingTotals(ExampleSeries(start), start, TimeSpan.FromHours(3));
        Assert.AreEqual(RainAccumulation.RollingTotal([10, 11, 11]), totals[^1].Value);
    }

    /// <summary>A point without a full window behind it must under-report rather than counting the raw since-reset accumulator as rainfall.</summary>
    [TestMethod]
    public void PointsWithoutAFullWindowUnderReport()
    {
        var start = DateTimeOffset.UnixEpoch;
        var totals = RainAccumulation.TrailingTotals(ExampleSeries(start), start, TimeSpan.FromHours(3));
        Assert.AreEqual(0.0, totals[0].Value); // the first reading's own value of 1 is not rain that fell in the window
        CollectionAssert.AreEqual(
            new[] { 0.0, 2.0, 2.0, 4.0, 7.0, 7.0, 5.0, 0.0, 1.0, 1.0 }, totals.Select(p => p.Value).ToArray());
    }

    /// <summary>A station counter reset inside a window must not produce negative rainfall.</summary>
    [TestMethod]
    public void StationResetInsideAWindowNeverGoesNegative()
    {
        var start = DateTimeOffset.UnixEpoch;
        var totals = RainAccumulation.TrailingTotals(
            ExampleSeries(start, [100, 120, 5, 6]), start, TimeSpan.FromHours(2));
        CollectionAssert.AreEqual(new[] { 0.0, 20.0, 25.0, 6.0 }, totals.Select(p => p.Value).ToArray());
        Assert.IsTrue(totals.All(p => p.Value >= 0));
    }

    /// <summary>An empty series must produce no points rather than failing.</summary>
    [TestMethod]
    public void EmptySeriesReturnsNoPoints()
    {
        Assert.AreEqual(0, RainAccumulation.TrailingTotals([], DateTimeOffset.UnixEpoch).Count);
    }

    /// <summary>The total for a window must be the rain between its first and last readings — readings outside it (the chart's lead-in included) must be ignored.</summary>
    [TestMethod]
    public void TotalCountsOnlyReadingsInsideTheWindow()
    {
        var start = DateTimeOffset.UnixEpoch;
        // Readings at hours 2..5 are 3, 5, 10, 10: 7 mm fell between them.
        Assert.AreEqual(7.0, RainAccumulation.Total(ExampleSeries(start), start.AddHours(2), start.AddHours(5)));
    }

    /// <summary>The whole series' window must give the same figure as RollingTotal over every value.</summary>
    [TestMethod]
    public void TotalOverTheWholeSeriesMatchesRollingTotal()
    {
        var start = DateTimeOffset.UnixEpoch;
        var series = ExampleSeries(start);
        Assert.AreEqual(RainAccumulation.RollingTotal(series.Select(p => p.Value)), RainAccumulation.Total(series, series[0].Date, series[^1].Date));
    }

    /// <summary>A station reset inside the window must count the post-reset reading as new rain, not as negative rain.</summary>
    [TestMethod]
    public void TotalAcrossAStationResetNeverGoesNegative()
    {
        var start = DateTimeOffset.UnixEpoch;
        Assert.AreEqual(23.0, RainAccumulation.Total(ExampleSeries(start, [100, 120, 3]), start, start.AddHours(2)));
    }

    /// <summary>A window holding one reading has nothing to measure a change from (0); one holding none has no figure at all (null).</summary>
    [TestMethod]
    public void TotalForAWindowWithOneOrNoReadings()
    {
        var start = DateTimeOffset.UnixEpoch;
        var series = ExampleSeries(start);
        Assert.AreEqual(0.0, RainAccumulation.Total(series, start, start.AddMinutes(1)));
        Assert.IsNull(RainAccumulation.Total(series, start.AddMinutes(1), start.AddMinutes(2)));
    }
}
