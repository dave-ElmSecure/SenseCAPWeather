using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Models;

/// <summary>
/// Label/unit/icon metadata for SenseCAP measurement IDs — mirrors
/// apache/cgi-bin/_measurements.py. Uses standard Unicode emoji (rendered by
/// Windows' own bundled Segoe UI Emoji font) rather than Segoe Fluent
/// Icons/MDL2 Assets glyphs — those live at private-use-area codepoints this
/// port has no reliable reference for, and getting one wrong renders a blank
/// box instead of an icon. Same "swap the icon technology, keep the
/// semantics" substitution the macOS/iOS apps already made for the web
/// version's hand-drawn SVGs (SF Symbols there; emoji here).
/// </summary>
public static class MeasurementInfo
{
    /// <summary>Display metadata for one measurement_id.</summary>
    /// <param name="Label">Human-readable label (e.g. "Temperature").</param>
    /// <param name="Unit">SenseCAP's own unit string for this measurement (e.g. "°C").</param>
    /// <param name="Icon">Emoji glyph shown on the tile for this measurement.</param>
    public sealed record Info(string Label, string Unit, string Icon);

    /// <summary>measurement_id -> display metadata, for every sensor type relevant to a weather station. Anything not listed here falls back to <see cref="InfoFor"/>'s generic default.</summary>
    private static readonly Dictionary<string, Info> All = new()
    {
        ["4097"] = new Info(Loc.T("Temperature"), "°C", "🌡️"),
        ["4098"] = new Info(Loc.T("Humidity"), "%", "💧"),
        ["4099"] = new Info(Loc.T("Light Intensity"), "Lux", "☀️"),
        ["4100"] = new Info(Loc.T("CO2"), "ppm", "🫧"),
        ["4101"] = new Info(Loc.T("Barometric Pressure"), "Pa", "🎚️"),
        ["4102"] = new Info(Loc.T("Soil Temperature"), "°C", "🌡️"),
        ["4103"] = new Info(Loc.T("Soil Moisture"), "%", "💧"),
        ["4104"] = new Info(Loc.T("Wind Direction"), "°", "🧭"),
        ["4105"] = new Info(Loc.T("Wind Speed"), "m/s", "💨"),
        ["4113"] = new Info(Loc.T("Rainfall (hourly)"), "mm/hour", "🌧️"),
        ["4124"] = new Info(Loc.T("Water Temperature"), "°C", "🌡️"),
        ["4190"] = new Info(Loc.T("UV Index"), "", "🔆"),
        ["4191"] = new Info(Loc.T("Peak Wind Gust"), "m/s", "💨"),
        ["4202"] = new Info(Loc.T("Dew Point Temperature"), "°C", "🌡️"),
        ["4203"] = new Info(Loc.T("Temperature"), "°C", "🌡️"),
        // Displayed as a rolling 24-hour total (see RainAccumulation.cs),
        // not SenseCAP's own raw value for this measurement_id — which is a
        // running total since the station was last reset, not scoped to any
        // particular window. Label reflects that so a viewer isn't misled
        // into reading it as "since reset".
        ["4213"] = new Info(Loc.T("Rain (Last 24h)"), "mm", "🌧️"),
    };

    /// <summary>Preferred tile order; anything unlisted sorts after these, by measurement_id.</summary>
    private static readonly List<string> Priority =
    [
        "4097", "4113", "4105", "4213", "4191", "4098",
        "4101", "4104", "4099", "4190", "4100", "4202",
    ];

    /// <summary>
    /// Sort key placing readings in the app's preferred display order.
    /// </summary>
    /// <param name="measurementID">SenseCAP measurement_id string to rank.</param>
    /// <returns>A tuple <c>(rank, measurementID)</c> suitable for sorting — <c>rank</c> is the measurement's position in <see cref="Priority"/> (0 = shown first); anything not in <see cref="Priority"/> sorts after every prioritized measurement, with ties broken alphabetically by <paramref name="measurementID"/>.</returns>
    public static (int Rank, string MeasurementID) SortKey(string measurementID)
    {
        var index = Priority.IndexOf(measurementID);
        return (index < 0 ? Priority.Count : index, measurementID);
    }

    /// <summary>
    /// Looks up display metadata for a measurement_id.
    /// </summary>
    /// <param name="measurementID">SenseCAP measurement_id string to look up.</param>
    /// <returns>The registered <see cref="Info"/> for <paramref name="measurementID"/>, or a generic fallback ("Measurement &lt;id&gt;", no unit, question-mark icon) if it isn't one of the recognized weather-station measurement types.</returns>
    public static Info InfoFor(string measurementID) =>
        All.TryGetValue(measurementID, out var info) ? info : new Info(Loc.F("Measurement {0}", measurementID), "", "❓");

    /// <summary>The 16 standard compass-rose point labels, in clockwise order starting at North (index 0).</summary>
    private static readonly IReadOnlyList<string> CompassPoints =
    [
        "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
    ];

    /// <summary>
    /// Converts a wind-direction bearing to a 16-point compass label.
    /// </summary>
    /// <param name="degrees">Wind-direction bearing in degrees; normalized modulo 360 so negative values or values &gt;= 360 wrap correctly.</param>
    /// <returns>One of the 16 labels in <see cref="CompassPoints"/>.</returns>
    public static string CompassLabel(double degrees)
    {
        var normalized = degrees % 360;
        var positive = normalized < 0 ? normalized + 360 : normalized;
        var index = (int)Math.Round(positive / 22.5) % 16;
        return CompassPoints[index];
    }

    /// <summary>
    /// Translates one of the 16 English compass-point abbreviations (from
    /// <see cref="CompassLabel"/>, <see cref="WindRose.SectorNames"/>, or an
    /// NWS forecast's own wind direction) into the UI language — "SW" is
    /// "SO" in French and "ZW" in Dutch. The English form stays canonical
    /// everywhere else, so logic and tests don't depend on the language.
    /// </summary>
    /// <param name="point">An English compass abbreviation ("N" … "NNW"), or null.</param>
    /// <returns>Its translation; <paramref name="point"/> unchanged if it isn't one of the 16; null for null.</returns>
    public static string? LocalizedCompassPoint(string? point) =>
        point != null && CompassPoints.Contains(point) ? Loc.T(point) : point;

    /// <summary>Severity + label per the standard UV Index risk scale.</summary>
    public enum UVRisk
    {
        Low,
        Moderate,
        High,
        VeryHigh,
        Extreme,
    }

    /// <summary>Human-readable label for a <see cref="UVRisk"/> tier.</summary>
    public static string Label(this UVRisk risk) => risk switch
    {
        UVRisk.Low => Loc.T("Low"),
        UVRisk.Moderate => Loc.T("Moderate"),
        UVRisk.High => Loc.T("High"),
        UVRisk.VeryHigh => Loc.T("Very High"),
        UVRisk.Extreme => Loc.T("Extreme"),
        _ => throw new ArgumentOutOfRangeException(nameof(risk)),
    };

    /// <summary>The badge color tier this UV Index category renders in.</summary>
    public static Severity SeverityFor(this UVRisk risk) => risk switch
    {
        UVRisk.Low => Severity.Good,
        UVRisk.Moderate => Severity.Warning,
        UVRisk.High => Severity.Serious,
        UVRisk.VeryHigh or UVRisk.Extreme => Severity.Critical,
        _ => throw new ArgumentOutOfRangeException(nameof(risk)),
    };

    /// <summary>
    /// Classifies a raw UV Index reading into its risk tier.
    /// </summary>
    /// <param name="value">UV Index reading; valid range is non-negative, typically 0-11+.</param>
    /// <returns>The matching <see cref="UVRisk"/> case.</returns>
    public static UVRisk UvRisk(double value) => value switch
    {
        < 3 => UVRisk.Low,
        < 6 => UVRisk.Moderate,
        < 8 => UVRisk.High,
        < 11 => UVRisk.VeryHigh,
        _ => UVRisk.Extreme,
    };
}
