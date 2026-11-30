using System.Net.Http;
using System.Text.Json;

namespace SenseCAP_Weather.Networking;

/// <summary>
/// RainViewer's public weather-radar API (https://www.rainviewer.com/api.html)
/// — the frame list and tile URLs behind the Radar card. Free and keyless for
/// personal use, with "Weather data by RainViewer" shown under the map. Same
/// source and settings as apache/cgi-bin/_dashboard_cards.py's radar and
/// RainViewerClient.swift.
/// </summary>
public sealed class RainViewerClient
{
    /// <summary>The frame index: tile host plus the past ~2 hours of radar frames.</summary>
    public static readonly Uri MapsUri = new("https://api.rainviewer.com/public/weather-maps.json");

    /// <summary>Deepest zoom RainViewer's free tiles serve.</summary>
    public const int MaxZoom = 7;

    /// <summary>Colour scheme 2 ("Universal Blue"), smoothed, snow shown.</summary>
    public const string TileOptions = "2/1_1";

    /// <summary>One radar frame: scan time (Unix seconds) and the path appended to the host.</summary>
    public sealed record Frame(long Time, string Path);

    /// <summary>The tile host (e.g. "https://tilecache.rainviewer.com") and past frames, oldest first.</summary>
    public sealed record Maps(string Host, IReadOnlyList<Frame> Past);

    /// <summary>The HttpClient requests go through (tests inject a stub).</summary>
    private readonly HttpClient _httpClient;

    /// <param name="httpClient">Defaults to the app's shared client.</param>
    public RainViewerClient(HttpClient? httpClient = null)
    {
        _httpClient = httpClient ?? SharedHttpClient.Instance;
    }

    /// <summary>Fetches and parses the frame index.</summary>
    /// <exception cref="HttpRequestException">On a network or HTTP failure.</exception>
    /// <exception cref="JsonException">If the body isn't the expected shape.</exception>
    public async Task<Maps> FetchMapsAsync(CancellationToken cancellationToken = default)
    {
        var data = await _httpClient.GetByteArrayAsync(MapsUri, cancellationToken).ConfigureAwait(false);
        return ParseMaps(data);
    }

    /// <summary>Parses the frame index body.</summary>
    /// <param name="data">weather-maps.json's bytes.</param>
    /// <returns>Host and past frames (frames missing a time or path are skipped).</returns>
    /// <exception cref="JsonException">If there's no host or radar.past array.</exception>
    public static Maps ParseMaps(byte[] data)
    {
        using var document = JsonDocument.Parse(data);
        var root = document.RootElement;
        if (!root.TryGetProperty("host", out var host) || host.ValueKind != JsonValueKind.String
            || !root.TryGetProperty("radar", out var radar) || !radar.TryGetProperty("past", out var past)
            || past.ValueKind != JsonValueKind.Array)
        {
            throw new JsonException("Unexpected RainViewer response");
        }
        var frames = new List<Frame>();
        foreach (var frame in past.EnumerateArray())
        {
            if (frame.TryGetProperty("time", out var time) && time.TryGetInt64(out var t)
                && frame.TryGetProperty("path", out var path) && path.ValueKind == JsonValueKind.String)
            {
                frames.Add(new Frame(t, path.GetString()!));
            }
        }
        return new Maps(host.GetString()!, frames);
    }

    /// <summary>One radar tile's URL.</summary>
    public static Uri TileUri(string host, Frame frame, int z, int x, int y) =>
        new($"{host}{frame.Path}/256/{z}/{x}/{y}/{TileOptions}.png");

    /// <summary>The fractional Web Mercator tile coordinates of a position at a zoom.</summary>
    /// <returns>(x, y) in tiles; the integer parts name the tile, the fractions the point inside it.</returns>
    public static (double X, double Y) TileCoordinates(double latitude, double longitude, int zoom)
    {
        var n = Math.Pow(2, zoom);
        var lat = Math.Clamp(latitude, -85.0511, 85.0511) * Math.PI / 180;
        var x = (longitude + 180) / 360 * n;
        var y = (1 - Math.Log(Math.Tan(lat) + 1 / Math.Cos(lat)) / Math.PI) / 2 * n;
        return (x, y);
    }
}
