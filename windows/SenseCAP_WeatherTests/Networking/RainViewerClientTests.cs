using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Networking;

namespace SenseCAP_WeatherTests.Networking;

/// <summary>Tests for <see cref="RainViewerClient"/>'s parsing and tile maths.</summary>
[TestClass]
public class RainViewerClientTests
{
    /// <summary>Host and frames parse; a frame without a path is skipped; the tile URL has RainViewer's layout.</summary>
    [TestMethod]
    public void ParsesMapsAndBuildsTileUri()
    {
        var json = """{"host":"https://tilecache.rainviewer.com","radar":{"past":[{"time":1700000000,"path":"/v2/radar/1700000000"},{"time":1700000600}]}}""";
        var maps = RainViewerClient.ParseMaps(Encoding.UTF8.GetBytes(json));
        Assert.AreEqual("https://tilecache.rainviewer.com", maps.Host);
        Assert.AreEqual(1, maps.Past.Count);
        Assert.AreEqual("https://tilecache.rainviewer.com/v2/radar/1700000000/256/6/10/22/2/1_1.png",
                        RainViewerClient.TileUri(maps.Host, maps.Past[0], 6, 10, 22).ToString());
    }

    /// <summary>A body without radar.past is rejected.</summary>
    [TestMethod]
    public void RejectsUnexpectedShape() =>
        Assert.ThrowsException<System.Text.Json.JsonException>(() => RainViewerClient.ParseMaps(Encoding.UTF8.GetBytes("""{"host":"x"}""")));

    /// <summary>(0, 0) is the centre of the world at any zoom; Seattle at zoom 6 is in tile (10, 22).</summary>
    [TestMethod]
    public void TileCoordinates()
    {
        var (x, y) = RainViewerClient.TileCoordinates(0, 0, 6);
        Assert.AreEqual(32, x, 1e-9);
        Assert.AreEqual(32, y, 1e-9);
        var (sx, sy) = RainViewerClient.TileCoordinates(47.6062, -122.3321, 6);
        Assert.AreEqual(10, (int)sx);
        Assert.AreEqual(22, (int)sy);
    }
}
