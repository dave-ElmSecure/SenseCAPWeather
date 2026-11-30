using System.IO;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for <see cref="DayRecord"/>, <see cref="StationRecords"/> and <see cref="RecordsStore"/>'s local storage — mirrors RecordsStoreTests.swift. Each test uses its own temp directory.</summary>
[TestClass]
public class RecordsStoreTests
{
    /// <summary>The test's scratch directory.</summary>
    private string _directory = "";

    [TestInitialize]
    public void SetUp() => _directory = Directory.CreateTempSubdirectory("records-tests").FullName;

    [TestCleanup]
    public void TearDown() => Directory.Delete(_directory, recursive: true);

    /// <summary>Rain sums only increases, so a mid-day reset isn't negative rain; readings outside the day are ignored.</summary>
    [TestMethod]
    public void SummarizeDay()
    {
        var start = DateTimeOffset.FromUnixTimeSeconds(1_700_000_000);
        var end = start.AddDays(1);
        var series = new Dictionary<string, List<HistoryPoint>>
        {
            ["4097"] = [new(start.AddHours(-1), 40), new(start.AddHours(1), 10), new(start.AddHours(5), 20)],
            ["4191"] = [new(start.AddHours(2), 7.5)],
            ["4213"] = [new(start.AddHours(1), 5), new(start.AddHours(2), 7), new(start.AddHours(3), 0), new(start.AddHours(4), 1.5)],
        };
        var day = DayRecord.From(series, start, end);
        Assert.AreEqual(20.0, day.Tmax);
        Assert.AreEqual(10.0, day.Tmin);
        Assert.AreEqual(7.5, day.Gust);
        Assert.AreEqual(3.5, day.Rain);
        Assert.IsTrue(DayRecord.From(new Dictionary<string, List<HistoryPoint>>(), start, end).IsEmpty);
    }

    /// <summary>Records pick the extremes and their days; month degree days count only this month up to today; dry days aren't "wettest".</summary>
    [TestMethod]
    public void ComputeRecords()
    {
        var days = new Dictionary<string, DayRecord>
        {
            ["2026-10-31"] = new(30, -5, 20, 12),
            ["2026-11-01"] = new(15, 5, 10, 0),
            ["2026-11-02"] = new(12, 2, 25, 3),
            ["2026-11-03"] = new(),
        };
        var r = StationRecords.From(days, "2026-11-02");
        Assert.AreEqual(new RecordEntry(30, "2026-10-31"), r.High);
        Assert.AreEqual(new RecordEntry(-5, "2026-10-31"), r.Low);
        Assert.AreEqual(new RecordEntry(25, "2026-11-02"), r.Gust);
        Assert.AreEqual(new RecordEntry(12, "2026-10-31"), r.Wettest);
        Assert.AreEqual("2026-10-31", r.Since);
        Assert.AreEqual(3, r.DayCount);
        Assert.AreEqual((DerivedValues.DegreeDayBaseC - 10) + (DerivedValues.DegreeDayBaseC - 7), r.MonthHeating, 1e-9);
    }

    /// <summary>Missing days run newest first from yesterday, skip stored days, and today's readings join the records without being saved.</summary>
    [TestMethod]
    public void MissingDaysAndToday()
    {
        var zone = TimeZoneInfo.Utc;
        var store = new RecordsStore("2CF7-F1C0", _directory, zone);
        var now = new DateTimeOffset(2026, 11, 29, 15, 0, 0, TimeSpan.Zero);
        var missing = store.MissingDays(now);
        Assert.AreEqual(RecordsStore.HistoryDays, missing.Count);
        Assert.AreEqual("2026-11-28", store.DayKey(missing[0]));
        store.StoredDays()["2026-11-28"] = new DayRecord(5, 1);
        Assert.AreEqual("2026-11-27", store.DayKey(store.MissingDays(now)[0]));
        var today = new Dictionary<string, List<HistoryPoint>> { ["4097"] = [new(now.AddHours(-1), 9)] };
        var records = store.Records(today, now);
        Assert.AreEqual(new RecordEntry(9, "2026-11-29"), records.High);
        Assert.IsFalse(store.StoredDays().ContainsKey("2026-11-29"));
    }
}
