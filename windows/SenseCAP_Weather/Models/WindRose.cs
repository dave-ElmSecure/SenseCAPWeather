namespace SenseCAP_Weather.Models;

/// <summary>
/// How often the wind blew from each direction, and how hard, over the last
/// 24 hours, 7 days or 30 days — the Wind Rose card. A port of apache/cgi-bin/_wind_rose.py's
/// binning and Models/WindRose.swift.
/// </summary>
public sealed class WindRose
{
    /// <summary>Compass sectors: 16 of 22.5°, sector 0 centred on north.</summary>
    public const int SectorCount = 16;

    /// <summary>Compass-point names of the sectors, clockwise from north.</summary>
    public static readonly string[] SectorNames =
        ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];

    /// <summary>Below this speed, m/s, a reading is calm.</summary>
    public const double CalmMPS = 0.5;

    /// <summary>Lower edges of the speed bands, m/s: 0.5–2, 2–4, 4–6, 6–8, ≥ 8.</summary>
    public static readonly double[] SpeedBandsMPS = [0.5, 2, 4, 6, 8];

    /// <summary>SenseCAP measurement_id of Wind Direction, degrees.</summary>
    public const string DirectionID = "4104";

    /// <summary>SenseCAP measurement_id of Wind Speed, m/s.</summary>
    public const string SpeedID = "4105";

    /// <summary>
    /// Records to request per measurement for a range's rose: 600 for 24
    /// hours, 3,000 for 7 days, 12,000 for 30 days. A station reports about
    /// every 5 minutes, so 30 days is ~8,640 readings at an exact 5 minutes (this station sends ~8,700) — more than the
    /// charts' 30-day cap (6,000), which would silently cut the rose to ~21
    /// days. Matches apache/cgi-bin/_wind_rose.py's RANGES.
    /// </summary>
    public static int Limit(HistoryRange range) => range switch
    {
        HistoryRange.Day => 600,
        HistoryRange.Week => 3000,
        HistoryRange.Month => 12000,
        _ => throw new ArgumentOutOfRangeException(nameof(range)),
    };

    /// <summary>Largest gap between paired direction/speed readings.</summary>
    public static readonly TimeSpan PairTolerance = TimeSpan.FromSeconds(60);

    /// <summary>Counts per sector (outer) per speed band (inner).</summary>
    public int[][] Sectors { get; } = Enumerable.Range(0, SectorCount).Select(_ => new int[SpeedBandsMPS.Length]).ToArray();

    /// <summary>Readings below <see cref="CalmMPS"/>.</summary>
    public int Calm { get; private set; }

    /// <summary>All paired readings, calm included.</summary>
    public int Total { get; private set; }

    /// <summary>Bins (direction °, speed m/s) pairs.</summary>
    public WindRose(IEnumerable<(double Direction, double Speed)> pairs)
    {
        const double width = 360.0 / SectorCount;
        foreach (var (direction, speed) in pairs)
        {
            Total++;
            if (speed < CalmMPS)
            {
                Calm++;
                continue;
            }
            var d = direction % 360;
            if (d < 0)
            {
                d += 360;
            }
            var sector = (int)((d + width / 2) / width) % SectorCount;
            var band = Array.FindLastIndex(SpeedBandsMPS, low => speed >= low);
            Sectors[sector][Math.Max(0, band)]++;
        }
    }

    /// <summary>Pairs each speed with the nearest direction reading within <see cref="PairTolerance"/>, then bins.</summary>
    /// <param name="directions">Wind Direction readings, ascending.</param>
    /// <param name="speeds">Wind Speed readings, ascending.</param>
    public static WindRose FromSeries(IReadOnlyList<HistoryPoint> directions, IReadOnlyList<HistoryPoint> speeds)
    {
        var pairs = new List<(double, double)>();
        var i = 0;
        foreach (var s in speeds)
        {
            while (i + 1 < directions.Count && (directions[i + 1].Date - s.Date).Duration() <= (directions[i].Date - s.Date).Duration())
            {
                i++;
            }
            if (directions.Count > 0 && (directions[i].Date - s.Date).Duration() <= PairTolerance)
            {
                pairs.Add((directions[i].Value, s.Value));
            }
        }
        return new WindRose(pairs);
    }

    /// <summary>The sector the wind came from most often, or null if all calm/empty.</summary>
    public int? PrevailingSector
    {
        get
        {
            var totals = Sectors.Select(s => s.Sum()).ToArray();
            var peak = totals.Max();
            return peak > 0 ? Array.IndexOf(totals, peak) : null;
        }
    }
}
