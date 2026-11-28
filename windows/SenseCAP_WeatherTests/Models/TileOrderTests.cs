using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for <see cref="TileOrder"/> — mirrors macos/'s TileOrderTests.swift.</summary>
[TestClass]
public class TileOrderTests
{
    /// <summary>Encoding then decoding returns the same IDs; "" means no custom order.</summary>
    [TestMethod]
    public void EncodeDecodeRoundTrip()
    {
        var ids = new List<string> { "4105", "air_quality", "4097" };
        CollectionAssert.AreEqual(ids, TileOrder.Decode(TileOrder.Encode(ids)));
        Assert.AreEqual(0, TileOrder.Decode("").Count);
        CollectionAssert.AreEqual(new List<string> { "4097", "4105" }, TileOrder.Decode("4097,,4105"));
    }

    /// <summary>With nothing saved, tiles follow the default order, Air Quality last.</summary>
    [TestMethod]
    public void OrderedWithNothingSavedUsesDefaultOrder()
    {
        CollectionAssert.AreEqual(
            new List<string> { "4097", "4113", "4105", "air_quality" },
            TileOrder.Ordered(new[] { "air_quality", "4105", "4097", "4113" }, new List<string>()));
    }

    /// <summary>Saved tiles come first in saved order, then the rest in default order; saved IDs not on screen are ignored.</summary>
    [TestMethod]
    public void OrderedFollowsSavedOrderThenDefault()
    {
        CollectionAssert.AreEqual(
            new List<string> { "air_quality", "4105", "4097", "4113" },
            TileOrder.Ordered(new[] { "4097", "4113", "4105", "air_quality" }, new List<string> { "air_quality", "9999", "4105" }));
    }

    /// <summary>Saving a rearrangement keeps saved IDs that aren't on screen now.</summary>
    [TestMethod]
    public void SavingKeepsOffscreenIDs()
    {
        CollectionAssert.AreEqual(
            new List<string> { "4105", "4097", "air_quality" },
            TileOrder.Saving(new List<string> { "4105", "4097" }, new List<string> { "4097", "air_quality", "4105" }));
    }

    /// <summary>Hiding adds a tile once; showing removes it.</summary>
    [TestMethod]
    public void SettingHidden()
    {
        CollectionAssert.AreEqual(new List<string> { "4105", "4097" }, TileOrder.SettingHidden("4097", true, ["4105"]));
        CollectionAssert.AreEqual(new List<string> { "4097" }, TileOrder.SettingHidden("4097", true, ["4097"]));
        CollectionAssert.AreEqual(new List<string> { "4105" }, TileOrder.SettingHidden("4097", false, ["4097", "4105"]));
    }
}
