using System.Globalization;
using System.Text.Json;

namespace SenseCAP_Weather.Models;

/// <summary>
/// How severe a National Weather Service alert is, per its CAP <c>severity</c>
/// field. Declared most to least severe, so the numeric order is the sort
/// order. Views/NWSAlertViews.cs maps it to a colour.
/// </summary>
public enum NWSAlertSeverity
{
    /// <summary>Extraordinary threat to life or property ("Extreme").</summary>
    Extreme = 0,
    /// <summary>Significant threat to life or property ("Severe").</summary>
    Severe = 1,
    /// <summary>Possible threat to life or property ("Moderate").</summary>
    Moderate = 2,
    /// <summary>Minimal to no known threat ("Minor").</summary>
    Minor = 3,
    /// <summary>NWS gave no severity, or one this app doesn't recognise.</summary>
    Unknown = 4,
}

/// <summary>
/// One National Weather Service alert (watch, warning, advisory or
/// statement) in force for the station's position — mirrors
/// apache/cgi-bin/_nws_alerts.py's normalized alert dict and
/// Models/NWSAlert.swift. Built by <see cref="Normalize"/> from
/// api.weather.gov's /alerts/active response; fetched by
/// Networking/NWSAlertsClient.cs.
/// </summary>
/// <param name="Id">NWS's alert id (a URN), or "&lt;event&gt;|&lt;headline&gt;" if NWS gave none — unique within one normalized list.</param>
/// <param name="Event">The event name, e.g. "Wind Advisory". Never empty.</param>
/// <param name="Headline">NWS's one-line headline; may be "".</param>
/// <param name="Severity">How severe it is.</param>
/// <param name="Starts">When it takes effect (<c>onset</c>, else <c>effective</c>), or null if neither parsed.</param>
/// <param name="Ends">When it ends (<c>ends</c>, else <c>expires</c>), or null if neither parsed.</param>
/// <param name="Sender">The issuing office, e.g. "NWS Seattle WA"; may be "".</param>
/// <param name="Area">The affected zones; may be "".</param>
/// <param name="Description">What's happening, re-flowed into paragraphs (see <see cref="Reflow"/>); may be "".</param>
/// <param name="Instruction">What to do, re-flowed the same way; may be "".</param>
public sealed record NWSAlert(
    string Id,
    string Event,
    string Headline,
    NWSAlertSeverity Severity,
    DateTimeOffset? Starts,
    DateTimeOffset? Ends,
    string Sender,
    string Area,
    string Description,
    string Instruction)
{
    /// <summary>
    /// Maps NWS's <c>severity</c> string.
    /// </summary>
    /// <param name="text">"Extreme", "Severe", "Moderate", "Minor", or anything else (including null).</param>
    /// <returns>The matching severity, or <see cref="NWSAlertSeverity.Unknown"/>.</returns>
    public static NWSAlertSeverity ParseSeverity(string? text) => text switch
    {
        "Extreme" => NWSAlertSeverity.Extreme,
        "Severe" => NWSAlertSeverity.Severe,
        "Moderate" => NWSAlertSeverity.Moderate,
        "Minor" => NWSAlertSeverity.Minor,
        _ => NWSAlertSeverity.Unknown,
    };

    /// <summary>
    /// Joins NWS's hard-wrapped lines into paragraphs — the same algorithm as
    /// _nws_alerts.py's reflow(): split into lines, trim each; an empty line
    /// ends a paragraph; each paragraph is its lines joined by single spaces,
    /// whitespace runs collapsed; paragraphs joined by a blank line.
    /// </summary>
    /// <param name="text">NWS description/instruction text, or null.</param>
    /// <returns>The re-flowed text; "" for null/empty/whitespace-only.</returns>
    public static string Reflow(string? text)
    {
        if (string.IsNullOrEmpty(text))
        {
            return "";
        }
        var paragraphs = new List<string>();
        var current = new List<string>();
        foreach (var rawLine in text.Replace("\r\n", "\n").Replace('\r', '\n').Split('\n'))
        {
            var line = string.Join(' ', rawLine.Split([' ', '\t'], StringSplitOptions.RemoveEmptyEntries));
            if (line.Length > 0)
            {
                current.Add(line);
            }
            else if (current.Count > 0)
            {
                paragraphs.Add(string.Join(' ', current));
                current.Clear();
            }
        }
        if (current.Count > 0)
        {
            paragraphs.Add(string.Join(' ', current));
        }
        return string.Join("\n\n", paragraphs);
    }

    /// <summary>
    /// Turns an /alerts/active response body into display-ready alerts — the
    /// same rules as _nws_alerts.py's normalize_alerts(): drops
    /// cancellations, alerts with no event name, and alerts already ended;
    /// keeps only the first of any with the same event and headline; sorts
    /// most severe first, then earliest start (no start sorts last).
    /// </summary>
    /// <param name="json">The raw response body (GeoJSON). Anything unparseable gives an empty list.</param>
    /// <param name="now">The current time, for dropping ended alerts.</param>
    /// <returns>The alerts, possibly empty.</returns>
    public static IReadOnlyList<NWSAlert> Normalize(string json, DateTimeOffset now)
    {
        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(json);
        }
        catch (JsonException)
        {
            return [];
        }
        using var _ = document;
        if (document.RootElement.ValueKind != JsonValueKind.Object
            || !document.RootElement.TryGetProperty("features", out var features)
            || features.ValueKind != JsonValueKind.Array)
        {
            return [];
        }

        var alerts = new List<NWSAlert>();
        var seen = new HashSet<string>();
        foreach (var feature in features.EnumerateArray())
        {
            if (feature.ValueKind != JsonValueKind.Object
                || !feature.TryGetProperty("properties", out var props)
                || props.ValueKind != JsonValueKind.Object)
            {
                continue;
            }
            if (GetString(props, "messageType") == "Cancel")
            {
                continue;
            }
            var eventName = Text(props, "event");
            if (eventName.Length == 0)
            {
                continue;
            }
            var ends = GetTime(props, "ends") ?? GetTime(props, "expires");
            if (ends is { } end && end <= now)
            {
                continue;
            }
            var headline = Text(props, "headline");
            if (!seen.Add(eventName + "\u001F" + headline))
            {
                continue;
            }
            alerts.Add(new NWSAlert(
                Id: GetString(props, "id") ?? GetString(feature, "id") ?? $"{eventName}|{headline}",
                Event: eventName,
                Headline: headline,
                Severity: ParseSeverity(GetString(props, "severity")),
                Starts: GetTime(props, "onset") ?? GetTime(props, "effective"),
                Ends: ends,
                Sender: Text(props, "senderName"),
                Area: Text(props, "areaDesc"),
                Description: Reflow(GetString(props, "description")),
                Instruction: Reflow(GetString(props, "instruction"))));
        }
        // OrderBy/ThenBy is a stable sort, so equal-ranked alerts keep NWS's order.
        return alerts
            .OrderBy(alert => alert.Severity)
            .ThenBy(alert => alert.Starts ?? DateTimeOffset.MaxValue)
            .ToList();
    }

    /// <summary>A string property's value, or null if missing or not a string.</summary>
    private static string? GetString(JsonElement element, string property) =>
        element.TryGetProperty(property, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() : null;

    /// <summary>A string property's value trimmed, or "" if missing or not a string.</summary>
    private static string Text(JsonElement element, string property) => GetString(element, property)?.Trim() ?? "";

    /// <summary>An ISO-8601 time property, or null if missing or unparseable.</summary>
    private static DateTimeOffset? GetTime(JsonElement element, string property) =>
        DateTimeOffset.TryParse(GetString(element, property), CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out var time)
            ? time
            : null;
}
