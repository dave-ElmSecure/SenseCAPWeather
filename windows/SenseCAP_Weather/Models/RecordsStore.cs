using System.Globalization;
using System.IO;
using System.Text.Json;
using SenseCAP_Weather.Networking;

namespace SenseCAP_Weather.Models;

/// <summary>One local day's summary (raw units: °C, m/s, mm); a null field means no readings for it. Mirrors apache/cgi-bin/_records.py's day dict and RecordsStore.swift's DayRecord.</summary>
public sealed record DayRecord(double? Tmax = null, double? Tmin = null, double? Gust = null, double? Rain = null)
{
    /// <summary>True when the day had no data at all.</summary>
    public bool IsEmpty => Tmax == null && Tmin == null && Gust == null && Rain == null;

    /// <summary>Summarizes the readings in [start, end); rain sums only non-negative steps of Rain Accumulation, so a station reset can't count as negative rain.</summary>
    public static DayRecord From(IReadOnlyDictionary<string, List<HistoryPoint>> series, DateTimeOffset start, DateTimeOffset end)
    {
        List<double> InDay(string id) =>
            series.TryGetValue(id, out var points) ? points.Where(p => p.Date >= start && p.Date < end).Select(p => p.Value).ToList() : [];

        var temps = InDay("4097");
        var gusts = InDay("4191");
        var rain = InDay("4213");
        double? rainTotal = rain.Count == 0 ? null
            : Math.Round(rain.Zip(rain.Skip(1), (a, b) => Math.Max(0, b - a)).Sum(), 2);
        return new DayRecord(temps.Count > 0 ? temps.Max() : null, temps.Count > 0 ? temps.Min() : null,
                             gusts.Count > 0 ? gusts.Max() : null, rainTotal);
    }
}

/// <summary>A record value and the "yyyy-MM-dd" day it was set.</summary>
public sealed record RecordEntry(double Value, string Day);

/// <summary>The station's records computed from day summaries, plus month-to-date degree days (°C·days).</summary>
public sealed record StationRecords(RecordEntry? High, RecordEntry? Low, RecordEntry? Gust, RecordEntry? Wettest,
                                    string? Since, int DayCount, double MonthHeating, double MonthCooling)
{
    /// <summary>The records across <paramref name="days"/>, with degree days for <paramref name="today"/>'s month.</summary>
    public static StationRecords From(IReadOnlyDictionary<string, DayRecord> days, string today)
    {
        RecordEntry? high = null, low = null, gust = null, wettest = null;
        double heating = 0, cooling = 0;
        var dated = days.Where(d => !d.Value.IsEmpty).OrderBy(d => d.Key, StringComparer.Ordinal).ToList();
        foreach (var (day, s) in dated)
        {
            if (s.Tmax is { } tmax && (high == null || tmax > high.Value)) high = new(tmax, day);
            if (s.Tmin is { } tmin && (low == null || tmin < low.Value)) low = new(tmin, day);
            if (s.Gust is { } g && (gust == null || g > gust.Value)) gust = new(g, day);
            if (s.Rain is { } r && r > 0 && (wettest == null || r > wettest.Value)) wettest = new(r, day);
            if (day[..8] == today[..8] && string.CompareOrdinal(day, today) <= 0 && s.Tmin is { } lo && s.Tmax is { } hi)
            {
                var dd = DerivedValues.DegreeDays(lo, hi);
                heating += dd.Heating;
                cooling += dd.Cooling;
            }
        }
        return new StationRecords(high, low, gust, wettest, dated.Count > 0 ? dated[0].Key : null, dated.Count, heating, cooling);
    }
}

/// <summary>
/// Persists one summary per complete local day (JSON under
/// %LOCALAPPDATA%\SenseCAP_Weather, one file per device), so the Records card
/// reaches back further than SenseCAP's ~3-month window. Each refresh fills
/// at most <see cref="BackfillDaysPerRefresh"/> missing days, newest first; a
/// stored day is never re-fetched. A port of apache/cgi-bin/_records.py and
/// RecordsStore.swift.
/// </summary>
public sealed class RecordsStore
{
    /// <summary>How far back SenseCAP keeps raw readings, days.</summary>
    public const int HistoryDays = 90;

    /// <summary>Missing days fetched per refresh.</summary>
    public const int BackfillDaysPerRefresh = 3;

    private readonly string _filePath;
    private readonly TimeZoneInfo _zone;
    private Dictionary<string, DayRecord>? _days;

    /// <param name="deviceEUI">The station; only letters and digits go in the file name.</param>
    /// <param name="directory">Where to keep the file (defaults to the app's LocalAppData folder).</param>
    /// <param name="zone">Defines local days (defaults to the machine's).</param>
    public RecordsStore(string deviceEUI, string? directory = null, TimeZoneInfo? zone = null)
    {
        var safe = new string(deviceEUI.Where(char.IsLetterOrDigit).ToArray());
        directory ??= Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                   $"SenseCAP_Weather{StorageScope.Suffix}");
        _filePath = Path.Combine(directory, $"records-{(safe.Length > 0 ? safe : "unknown")}.json");
        _zone = zone ?? TimeZoneInfo.Local;
    }

    /// <summary>"yyyy-MM-dd" of a moment in the store's zone.</summary>
    public string DayKey(DateTimeOffset moment) =>
        TimeZoneInfo.ConvertTime(moment, _zone).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);

    /// <summary>Local midnight starting the day that contains <paramref name="moment"/>.</summary>
    private DateTimeOffset StartOfDay(DateTimeOffset moment)
    {
        var date = TimeZoneInfo.ConvertTime(moment, _zone).Date;
        return new DateTimeOffset(date, _zone.GetUtcOffset(date));
    }

    /// <summary>Local midnight <paramref name="days"/> days after the one starting at <paramref name="midnight"/>.</summary>
    private DateTimeOffset AddDays(DateTimeOffset midnight, int days)
    {
        var date = TimeZoneInfo.ConvertTime(midnight, _zone).Date.AddDays(days);
        return new DateTimeOffset(date, _zone.GetUtcOffset(date));
    }

    /// <summary>The stored days (empty if the file is missing or corrupt).</summary>
    public Dictionary<string, DayRecord> StoredDays()
    {
        if (_days != null)
        {
            return _days;
        }
        try
        {
            _days = JsonSerializer.Deserialize<Dictionary<string, DayRecord>>(File.ReadAllText(_filePath)) ?? [];
        }
        catch (Exception)
        {
            _days = [];
        }
        return _days;
    }

    private void Save()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(_filePath)!);
            var temp = _filePath + ".tmp";
            File.WriteAllText(temp, JsonSerializer.Serialize(StoredDays()));
            File.Move(temp, _filePath, overwrite: true);
        }
        catch (Exception)
        {
            // Records are a nicety; the card still shows what's in memory.
        }
    }

    /// <summary>Complete days still to fetch, newest first (yesterday back <see cref="HistoryDays"/>).</summary>
    public List<DateTimeOffset> MissingDays(DateTimeOffset now)
    {
        var stored = StoredDays();
        var today = StartOfDay(now);
        return Enumerable.Range(1, HistoryDays).Select(n => AddDays(today, -n)).Where(d => !stored.ContainsKey(DayKey(d))).ToList();
    }

    /// <summary>Fetches up to <see cref="BackfillDaysPerRefresh"/> missing days, then computes the records with today's running summary.</summary>
    public async Task<StationRecords> RefreshAsync(SenseCAPClient client, IReadOnlyDictionary<string, List<HistoryPoint>> todaySeries,
                                                   DateTimeOffset now, CancellationToken cancellationToken = default)
    {
        var added = false;
        foreach (var day in MissingDays(now).Take(BackfillDaysPerRefresh))
        {
            var end = AddDays(day, 1);
            try
            {
                var series = await client.FetchSeriesAsync(day, end, cancellationToken).ConfigureAwait(false);
                StoredDays()[DayKey(day)] = DayRecord.From(series, day, end);
                added = true;
            }
            catch (OperationCanceledException)
            {
                throw;
            }
            catch (Exception)
            {
                break;
            }
        }
        if (added)
        {
            Save();
        }
        return Records(todaySeries, now);
    }

    /// <summary>Records from stored days plus today's running summary, without fetching.</summary>
    public StationRecords Records(IReadOnlyDictionary<string, List<HistoryPoint>> todaySeries, DateTimeOffset now)
    {
        var merged = new Dictionary<string, DayRecord>(StoredDays());
        var today = DayRecord.From(todaySeries, StartOfDay(now), now.AddSeconds(1));
        if (!today.IsEmpty)
        {
            merged[DayKey(now)] = today;
        }
        return StationRecords.From(merged, DayKey(now));
    }
}
