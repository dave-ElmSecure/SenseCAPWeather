using System.Globalization;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Models;

/// <summary>
/// Current air-quality reading — mirrors get_air_quality() in
/// apache/cgi-bin/_air_quality.py. Not a SenseCAP measurement (no
/// measurementID) — Open-Meteo has no per-device data, only location-based,
/// so this pairs with a device location rather than the SenseCAP device.
/// </summary>
/// <param name="Aqi">Current U.S. Air Quality Index value.</param>
/// <param name="Pm2_5">Current PM2.5 concentration, µg/m³, or null if Open-Meteo doesn't report it.</param>
/// <param name="Pm10">Current PM10 concentration, µg/m³, or null if Open-Meteo doesn't report it.</param>
/// <param name="Time">The timestamp this reading represents.</param>
public sealed record AirQualityReading(int Aqi, double? Pm2_5, double? Pm10, DateTimeOffset Time);

/// <summary>
/// U.S. EPA Air Quality Index tiers — mirrors _AQI_TIERS in
/// apache/cgi-bin/_air_quality.py (same breakpoints), collapsed onto the
/// same 4-severity badge palette as UV risk (Unhealthy/Very Unhealthy/
/// Hazardous all render "critical" but keep their own label text).
/// </summary>
public enum AQIRisk
{
    /// <summary>AQI 0-50.</summary>
    Good,
    /// <summary>AQI 51-100.</summary>
    Moderate,
    /// <summary>AQI 101-150.</summary>
    UnhealthySensitive,
    /// <summary>AQI 151-200.</summary>
    Unhealthy,
    /// <summary>AQI 201-300.</summary>
    VeryUnhealthy,
    /// <summary>AQI 301 and above.</summary>
    Hazardous,
}

/// <summary>Extension helpers for <see cref="AQIRisk"/>.</summary>
public static class AQIRiskExtensions
{
    /// <summary>Human-readable label for an <see cref="AQIRisk"/> tier.</summary>
    public static string Label(this AQIRisk risk) => risk switch
    {
        AQIRisk.Good => Loc.T("Good"),
        AQIRisk.Moderate => Loc.T("Moderate"),
        AQIRisk.UnhealthySensitive => Loc.T("Unhealthy for Sensitive Groups"),
        AQIRisk.Unhealthy => Loc.T("Unhealthy"),
        AQIRisk.VeryUnhealthy => Loc.T("Very Unhealthy"),
        AQIRisk.Hazardous => Loc.T("Hazardous"),
        _ => throw new ArgumentOutOfRangeException(nameof(risk)),
    };

    /// <summary>The badge color tier this AQI category renders in.</summary>
    public static Severity SeverityFor(this AQIRisk risk) => risk switch
    {
        AQIRisk.Good => Severity.Good,
        AQIRisk.Moderate => Severity.Warning,
        AQIRisk.UnhealthySensitive => Severity.Serious,
        AQIRisk.Unhealthy or AQIRisk.VeryUnhealthy or AQIRisk.Hazardous => Severity.Critical,
        _ => throw new ArgumentOutOfRangeException(nameof(risk)),
    };

    /// <summary>
    /// Classifies a raw AQI value into its EPA tier.
    /// </summary>
    /// <param name="aqi">The U.S. Air Quality Index value to classify.</param>
    /// <returns>The matching <see cref="AQIRisk"/> case.</returns>
    public static AQIRisk Tier(int aqi) => aqi switch
    {
        < 51 => AQIRisk.Good,
        < 101 => AQIRisk.Moderate,
        < 151 => AQIRisk.UnhealthySensitive,
        < 201 => AQIRisk.Unhealthy,
        < 301 => AQIRisk.VeryUnhealthy,
        _ => AQIRisk.Hazardous,
    };
}

/// <summary>
/// AQI figures for use alongside the NWS forecast on Views/ForecastView —
/// mirrors get_air_quality_forecast() in apache/cgi-bin/_air_quality.py.
/// Open-Meteo's AQI forecast horizon (~4-5 days) is shorter than NWS's
/// 7-day one, so <see cref="NearestHourlyAqi"/>/<see cref="DailyAqi"/>
/// legitimately return null for the last day or two — callers just omit
/// the AQI figure for that period, not an error.
/// </summary>
/// <param name="Hourly">epoch ms -> AQI.</param>
/// <param name="Daily">"yyyy-MM-dd" (local date) -> max AQI that day.</param>
public sealed record AQIForecast(IReadOnlyDictionary<long, int> Hourly, IReadOnlyDictionary<string, int> Daily)
{
    /// <summary>A forecast with no data at all, used as the fallback when the Open-Meteo fetch itself fails (so the NWS forecast can still render without any AQI figures rather than failing the whole section).</summary>
    public static readonly AQIForecast Empty = new(new Dictionary<long, int>(), new Dictionary<string, int>());

    /// <summary>
    /// Looks up the AQI for the hour nearest <paramref name="date"/>, within
    /// <paramref name="tolerance"/> (handles the NWS and Open-Meteo hourly
    /// grids not landing on the exact same minute) — mirrors
    /// nearest_hourly_aqi() in _air_quality.py.
    /// </summary>
    /// <param name="date">The target timestamp to find the nearest hourly AQI reading for.</param>
    /// <param name="tolerance">Maximum allowed distance between <paramref name="date"/> and the nearest available hourly timestamp before giving up and returning null. Defaults to 30 minutes.</param>
    /// <returns>The AQI value for the closest hour within <paramref name="tolerance"/>, or null if nothing is close enough.</returns>
    public int? NearestHourlyAqi(DateTimeOffset date, TimeSpan? tolerance = null)
    {
        var toleranceMs = (long)(tolerance ?? TimeSpan.FromMinutes(30)).TotalMilliseconds;
        var epochMs = date.ToUnixTimeMilliseconds();
        if (Hourly.TryGetValue(epochMs, out var exact))
        {
            return exact;
        }
        int? best = null;
        var bestDelta = toleranceMs + 1;
        foreach (var (candidateMs, value) in Hourly)
        {
            var delta = Math.Abs(candidateMs - epochMs);
            if (delta < bestDelta)
            {
                best = value;
                bestDelta = delta;
            }
        }
        return bestDelta <= toleranceMs ? best : null;
    }

    /// <summary>
    /// Buckets by calendar date in <paramref name="timeZone"/> (matching how
    /// a person thinks of "today"/"tomorrow"), not by UTC date — mirrors
    /// _air_quality.py's <c>daily</c> dict, keyed by local date in the
    /// station's configured timezone there; this app has no equivalent
    /// config setting, so it uses the machine's own current timezone instead.
    /// </summary>
    /// <param name="date">The date to look up the day's max AQI for.</param>
    /// <param name="timeZone">Timezone used to resolve <paramref name="date"/> to a calendar date. Defaults to the machine's local timezone.</param>
    /// <returns>That calendar date's max AQI, or null if Open-Meteo's forecast horizon doesn't cover it.</returns>
    public int? DailyAqi(DateTimeOffset date, TimeZoneInfo? timeZone = null) =>
        Daily.TryGetValue(DateKey(date, timeZone), out var value) ? value : null;

    /// <summary>
    /// Formats <paramref name="date"/> as a "yyyy-MM-dd" key in <paramref name="timeZone"/>, matching the format <see cref="Daily"/>'s keys use.
    /// </summary>
    /// <param name="date">The date to format.</param>
    /// <param name="timeZone">Timezone to resolve the calendar date in. Defaults to the machine's local timezone.</param>
    /// <returns>The "yyyy-MM-dd" string key.</returns>
    public static string DateKey(DateTimeOffset date, TimeZoneInfo? timeZone = null)
    {
        var local = TimeZoneInfo.ConvertTime(date, timeZone ?? TimeZoneInfo.Local);
        return local.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    }
}
