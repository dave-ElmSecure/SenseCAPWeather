using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>Tests for DevicePosition/DeviceInfo (Models/DevicePosition.cs): simple field storage plus DeviceInfo's optional-name handling.</summary>
[TestClass]
public sealed class DevicePositionTests
{
    /// <summary>A DevicePosition must store its latitude/longitude exactly as given.</summary>
    [TestMethod]
    public void StoresLatitudeAndLongitude()
    {
        var position = new DevicePosition(47.6, -122.3);
        Assert.AreEqual(47.6, position.Latitude);
        Assert.AreEqual(-122.3, position.Longitude);
    }

    /// <summary>A DeviceInfo built with Name: null must report a null name (SenseCAP has none on file).</summary>
    [TestMethod]
    public void DeviceInfoNameCanBeNull()
    {
        var info = new DeviceInfo(new DevicePosition(1, 2), null);
        Assert.IsNull(info.Name);
    }

    /// <summary>A DeviceInfo built with an explicit name must carry it through unchanged.</summary>
    [TestMethod]
    public void DeviceInfoCarriesName()
    {
        var info = new DeviceInfo(new DevicePosition(1, 2), "Backyard");
        Assert.AreEqual("Backyard", info.Name);
    }
}
