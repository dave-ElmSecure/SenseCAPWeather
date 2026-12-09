using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>
/// Tests for NWSAlert (Models/NWSAlert.cs): Reflow() of NWS's hard-wrapped
/// text, and Normalize()'s field mapping, fallbacks, filtering
/// (cancellations, ended alerts, duplicates, malformed features) and
/// severity/start-time ordering — the same cases as apache/tests/
/// test__nws_alerts.py and the Swift NWSAlertTests, so every platform shows
/// the same alerts.
/// </summary>
[TestClass]
public sealed class NWSAlertTests
{
    /// <summary>Fixed "now" for every test: 2026-12-08 20:00 UTC.</summary>
    private static readonly DateTimeOffset Now = new(2026, 12, 8, 20, 0, 0, TimeSpan.Zero);

    /// <summary>One alert feature, with defaults overridden by <paramref name="overrides"/> (a null value removes the key).</summary>
    private static JsonObject Feature(params (string Key, string? Value)[] overrides)
    {
        var props = new JsonObject
        {
            ["id"] = "urn:oid:1", ["event"] = "Wind Advisory", ["headline"] = "Wind Advisory issued December 8",
            ["severity"] = "Moderate", ["messageType"] = "Alert",
            ["onset"] = "2026-12-08T22:00:00+00:00", ["ends"] = "2026-12-09T06:00:00+00:00",
            ["expires"] = "2026-12-09T04:00:00+00:00", ["senderName"] = "NWS Seattle WA",
            ["areaDesc"] = "Western Whatcom County",
            ["description"] = "* WHAT...South winds 25 to\n35 mph.\n\n* WHERE...Lowlands.",
            ["instruction"] = "Use extra caution\nwhen driving.",
        };
        foreach (var (key, value) in overrides)
        {
            if (value is null) { props.Remove(key); } else { props[key] = value; }
        }
        return new JsonObject { ["properties"] = props };
    }

    /// <summary>Serializes features into an /alerts/active-shaped body.</summary>
    private static string Body(params JsonNode?[] features) =>
        new JsonObject { ["features"] = new JsonArray(features) }.ToJsonString();

    /// <summary>Single line breaks become spaces; blank-line breaks (even whitespace-only lines) stay as one blank line.</summary>
    [TestMethod]
    public void ReflowJoinsWrappedLinesAndKeepsParagraphs()
    {
        Assert.AreEqual("Line one continues here.\n\nSecond paragraph ends.",
            NWSAlert.Reflow("Line one\r\ncontinues  here.\n\n\n\nSecond   paragraph\nends."));
        Assert.AreEqual("a\n\nb c", NWSAlert.Reflow("a\n \nb\tc"));
        Assert.AreEqual("", NWSAlert.Reflow(null));
        Assert.AreEqual("", NWSAlert.Reflow("  \n "));
    }

    /// <summary>Every field comes from the documented NWS property, with text re-flowed.</summary>
    [TestMethod]
    public void NormalizeMapsFields()
    {
        var alerts = NWSAlert.Normalize(Body(Feature()), Now);
        Assert.AreEqual(1, alerts.Count);
        var alert = alerts[0];
        Assert.AreEqual("Wind Advisory", alert.Event);
        Assert.AreEqual(NWSAlertSeverity.Moderate, alert.Severity);
        Assert.AreEqual("NWS Seattle WA", alert.Sender);
        Assert.AreEqual("Western Whatcom County", alert.Area);
        Assert.AreEqual(new DateTimeOffset(2026, 12, 8, 22, 0, 0, TimeSpan.Zero), alert.Starts);
        Assert.AreEqual(new DateTimeOffset(2026, 12, 9, 6, 0, 0, TimeSpan.Zero), alert.Ends);
        Assert.AreEqual("* WHAT...South winds 25 to 35 mph.\n\n* WHERE...Lowlands.", alert.Description);
        Assert.AreEqual("Use extra caution when driving.", alert.Instruction);
    }

    /// <summary>Without onset/ends, effective and expires are used instead.</summary>
    [TestMethod]
    public void NormalizeFallsBackToEffectiveAndExpires()
    {
        var alerts = NWSAlert.Normalize(Body(Feature(("onset", null), ("effective", "2026-12-08T19:00:00+00:00"), ("ends", null))), Now);
        Assert.AreEqual(new DateTimeOffset(2026, 12, 8, 19, 0, 0, TimeSpan.Zero), alerts[0].Starts);
        Assert.AreEqual(new DateTimeOffset(2026, 12, 9, 4, 0, 0, TimeSpan.Zero), alerts[0].Ends);
    }

    /// <summary>Cancellations, ended alerts, repeats and junk features are left out.</summary>
    [TestMethod]
    public void NormalizeDropsCancelledEndedDuplicateAndMalformed()
    {
        var alerts = NWSAlert.Normalize(Body(
            Feature(),
            Feature(("id", "urn:oid:2")),
            Feature(("event", "Flood Watch"), ("messageType", "Cancel")),
            Feature(("event", "Frost Advisory"), ("ends", "2026-12-08T19:59:00+00:00")),
            Feature(("event", "")),
            null, new JsonObject(), new JsonObject { ["properties"] = "nonsense" }), Now);
        CollectionAssert.AreEqual(new[] { "Wind Advisory" }, alerts.Select(a => a.Event).ToArray());
    }

    /// <summary>Most severe first; within a severity, earliest start; unrecognized severities rank as Unknown, last.</summary>
    [TestMethod]
    public void NormalizeSortsBySeverityThenStart()
    {
        var alerts = NWSAlert.Normalize(Body(
            Feature(("event", "B Minor"), ("headline", "1"), ("severity", "Minor")),
            Feature(("event", "Late Severe"), ("headline", "2"), ("severity", "Severe"), ("onset", "2026-12-09T01:00:00+00:00")),
            Feature(("event", "Odd"), ("headline", "3"), ("severity", "Bogus")),
            Feature(("event", "Early Severe"), ("headline", "4"), ("severity", "Severe"), ("onset", "2026-12-08T21:00:00+00:00")),
            Feature(("event", "Extreme"), ("headline", "5"), ("severity", "Extreme"))), Now);
        CollectionAssert.AreEqual(new[] { "Extreme", "Early Severe", "Late Severe", "B Minor", "Odd" }, alerts.Select(a => a.Event).ToArray());
        Assert.AreEqual(NWSAlertSeverity.Unknown, alerts[^1].Severity);
    }

    /// <summary>A body that isn't a FeatureCollection gives no alerts rather than an error.</summary>
    [TestMethod]
    public void NormalizeMalformedBodyYieldsNothing()
    {
        foreach (var text in new[] { "", "[]", "{}", "{\"features\": null}", "not json" })
        {
            Assert.AreEqual(0, NWSAlert.Normalize(text, Now).Count, text);
        }
    }
}
