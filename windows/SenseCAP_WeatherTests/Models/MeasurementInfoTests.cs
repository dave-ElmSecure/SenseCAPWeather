using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>
/// Tests for MeasurementInfo (Models/MeasurementInfo.cs): known/unknown
/// measurement lookup, sort-key ordering, compass-label conversion
/// (including wraparound and negative degrees), and UV Index risk
/// classification/severity mapping.
/// </summary>
[TestClass]
public sealed class MeasurementInfoTests
{
    /// <summary>A known measurement_id must return its registered label/unit.</summary>
    [TestMethod]
    public void KnownMeasurementReturnsItsInfo()
    {
        var info = MeasurementInfo.InfoFor("4097");
        Assert.AreEqual("Air Temperature", info.Label);
        Assert.AreEqual("°C", info.Unit);
    }

    /// <summary>An unknown measurement_id must fall back to a generic "Measurement &lt;id&gt;" label with an empty unit.</summary>
    [TestMethod]
    public void UnknownMeasurementFallsBackToGenericLabel()
    {
        var info = MeasurementInfo.InfoFor("9999");
        Assert.AreEqual("Measurement 9999", info.Label);
        Assert.AreEqual("", info.Unit);
    }

    /// <summary>Two prioritized measurements must sort in the same relative order as the priority list.</summary>
    [TestMethod]
    public void SortKeyOrdersPriorityMeasurementsFirst()
    {
        Assert.IsTrue(MeasurementInfo.SortKey("4097").CompareTo(MeasurementInfo.SortKey("4098")) < 0);
    }

    /// <summary>A prioritized measurement must sort before an unlisted one.</summary>
    [TestMethod]
    public void SortKeyPutsUnlistedMeasurementsLast()
    {
        var priorityKey = MeasurementInfo.SortKey("4097");
        var unlistedKey = MeasurementInfo.SortKey("9999");
        Assert.IsTrue(priorityKey.Rank < unlistedKey.Rank);
    }

    /// <summary>0 degrees must map to "N".</summary>
    [TestMethod]
    public void CompassLabelNorth() => Assert.AreEqual("N", MeasurementInfo.CompassLabel(0));

    /// <summary>90 degrees must map to "E".</summary>
    [TestMethod]
    public void CompassLabelEast() => Assert.AreEqual("E", MeasurementInfo.CompassLabel(90));

    /// <summary>360 and values above it must wrap back around to "N".</summary>
    [TestMethod]
    public void CompassLabelWrapsAbove360()
    {
        Assert.AreEqual("N", MeasurementInfo.CompassLabel(360));
        Assert.AreEqual("N", MeasurementInfo.CompassLabel(370));
    }

    /// <summary>A negative bearing must normalize correctly (e.g. -90 degrees is due west).</summary>
    [TestMethod]
    public void CompassLabelHandlesNegativeDegrees() => Assert.AreEqual("W", MeasurementInfo.CompassLabel(-90));

    /// <summary>UV Index values 0 up to (but not including) 3 must classify as Low.</summary>
    [TestMethod]
    public void UvRiskLow()
    {
        Assert.AreEqual(MeasurementInfo.UVRisk.Low, MeasurementInfo.UvRisk(0));
        Assert.AreEqual(MeasurementInfo.UVRisk.Low, MeasurementInfo.UvRisk(2.9));
    }

    /// <summary>UV Index values 3 up to (but not including) 6 must classify as Moderate.</summary>
    [TestMethod]
    public void UvRiskModerate()
    {
        Assert.AreEqual(MeasurementInfo.UVRisk.Moderate, MeasurementInfo.UvRisk(3));
        Assert.AreEqual(MeasurementInfo.UVRisk.Moderate, MeasurementInfo.UvRisk(5.9));
    }

    /// <summary>UV Index 6 must classify as High.</summary>
    [TestMethod]
    public void UvRiskHigh() => Assert.AreEqual(MeasurementInfo.UVRisk.High, MeasurementInfo.UvRisk(6));

    /// <summary>UV Index 8 must classify as VeryHigh.</summary>
    [TestMethod]
    public void UvRiskVeryHigh() => Assert.AreEqual(MeasurementInfo.UVRisk.VeryHigh, MeasurementInfo.UvRisk(8));

    /// <summary>UV Index 11 and above must classify as Extreme.</summary>
    [TestMethod]
    public void UvRiskExtremeBeyondEleven()
    {
        Assert.AreEqual(MeasurementInfo.UVRisk.Extreme, MeasurementInfo.UvRisk(11));
        Assert.AreEqual(MeasurementInfo.UVRisk.Extreme, MeasurementInfo.UvRisk(20));
    }

    /// <summary>Each UVRisk case must map to its documented Severity badge tier.</summary>
    [TestMethod]
    public void UvRiskSeverityMapping()
    {
        Assert.AreEqual(Severity.Good, MeasurementInfo.UVRisk.Low.SeverityFor());
        Assert.AreEqual(Severity.Warning, MeasurementInfo.UVRisk.Moderate.SeverityFor());
        Assert.AreEqual(Severity.Serious, MeasurementInfo.UVRisk.High.SeverityFor());
        Assert.AreEqual(Severity.Critical, MeasurementInfo.UVRisk.VeryHigh.SeverityFor());
        Assert.AreEqual(Severity.Critical, MeasurementInfo.UVRisk.Extreme.SeverityFor());
    }
}
