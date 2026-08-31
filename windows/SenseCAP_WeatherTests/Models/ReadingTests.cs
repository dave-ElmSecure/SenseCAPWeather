using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for HistoryRange (Models/Reading.cs): its span/limit/label values per preset range.</summary>
[TestClass]
public sealed class HistoryRangeTests
{
    /// <summary>Each range's Span() must match its documented lookback window.</summary>
    [TestMethod]
    public void Spans()
    {
        Assert.AreEqual(TimeSpan.FromHours(24), HistoryRange.Day.Span());
        Assert.AreEqual(TimeSpan.FromDays(7), HistoryRange.Week.Span());
        Assert.AreEqual(TimeSpan.FromDays(30), HistoryRange.Month.Span());
    }

    /// <summary>Each range's Limit() must match its documented record-count safety cap.</summary>
    [TestMethod]
    public void Limits()
    {
        Assert.AreEqual(600, HistoryRange.Day.Limit());
        Assert.AreEqual(3000, HistoryRange.Week.Limit());
        Assert.AreEqual(6000, HistoryRange.Month.Limit());
    }

    /// <summary>Each range's Label() must match its expected human-readable display text.</summary>
    [TestMethod]
    public void Labels()
    {
        Assert.AreEqual("24 Hours", HistoryRange.Day.Label());
        Assert.AreEqual("1 Week", HistoryRange.Week.Label());
        Assert.AreEqual("1 Month", HistoryRange.Month.Label());
    }
}

/// <summary>Tests for Reading (Models/Reading.cs): its structural-equality (record) semantics.</summary>
[TestClass]
public sealed class ReadingTests
{
    /// <summary>Two Readings with identical field values must compare equal — the record equivalent of Reading's Identifiable conformance keying off measurementID on the Apple side.</summary>
    [TestMethod]
    public void EqualsByValue()
    {
        var time = DateTimeOffset.UtcNow;
        var a = new Reading("4097", "Air Temperature", "°C", 20, time);
        var b = new Reading("4097", "Air Temperature", "°C", 20, time);
        Assert.AreEqual(a, b);
    }
}
