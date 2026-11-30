using System.Net.Http;
using System.Net;
using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_WeatherTests.Support;

namespace SenseCAP_WeatherTests.Networking;

/// <summary>
/// Tests for SenseCAPClient (Networking/SenseCAPClient.cs), against a
/// mocked HttpClient: FetchLatestReadingsAsync()'s parsing/sorting/auth-
/// header/error paths, FetchDeviceInfoAsync()'s position/name parsing
/// (including the POST+JSON request shape and the no-position error), and
/// FetchHistoryAsync()'s heterogeneous-shape parsing and empty-list handling.
/// </summary>
[TestClass]
public sealed class SenseCAPClientTests
{
    private Credentials _credentials = null!;
    private MockHttpMessageHandler _handler = null!;
    private SenseCAPClient _client = null!;

    /// <summary>Creates fresh credentials and a SenseCAPClient backed by a mocked HttpClient for each test.</summary>
    [TestInitialize]
    public void Setup()
    {
        _credentials = new Credentials("EUI123", "id", "key");
        (var httpClient, _handler) = MockHttpMessageHandler.CreateClient();
        _client = new SenseCAPClient(_credentials, httpClient);
    }

    private static HttpResponseMessage JsonResponse(int status, string body) => new((HttpStatusCode)status)
    {
        Content = new StringContent(body, Encoding.UTF8, "application/json"),
    };

    /// <summary>
    /// Multiple channels' readings must be flattened, sorted into the app's
    /// preferred display order, and kept in SenseCAP's own raw unit
    /// (unconverted — conversion now happens at render time, per the
    /// caller's UnitPreferences, not at fetch time; see the tile controls).
    /// </summary>
    [TestMethod]
    public async Task FetchLatestReadingsParsesAndSortsReadings()
    {
        const string body = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 5, "measurement_id": "4105", "time": "2024-01-01T00:00:00.000Z"}]},
            {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "2024-01-01T00:00:00.000Z"}]}
        ]}
        """;
        _handler.Handler = _ => JsonResponse(200, body);

        var readings = await _client.FetchLatestReadingsAsync();
        CollectionAssert.AreEqual(new[] { "4097", "4105" }, readings.Select(r => r.MeasurementID).ToArray()); // priority order
        Assert.AreEqual(20, readings[0].Value); // raw Celsius, unconverted
    }

    /// <summary>The outgoing request must include the device EUI in its URL and a Basic-auth Authorization header.</summary>
    [TestMethod]
    public async Task FetchLatestReadingsRequestIncludesBasicAuthAndDeviceEUI()
    {
        HttpRequestMessage? captured = null;
        _handler.Handler = request =>
        {
            captured = request;
            return JsonResponse(200, """{"code": "0", "data": []}""");
        };
        await _client.FetchLatestReadingsAsync();

        Assert.IsNotNull(captured?.RequestUri);
        StringAssert.Contains(captured!.RequestUri!.ToString(), "device_eui=EUI123");
        Assert.IsNotNull(captured.Headers.Authorization);
        Assert.AreEqual("Basic", captured.Headers.Authorization!.Scheme);
    }

    /// <summary>A SenseCAP application-level error response (non-"0" code) must throw SenseCAPException(Api) carrying SenseCAP's own message.</summary>
    [TestMethod]
    public async Task FetchLatestReadingsApiErrorCode()
    {
        _handler.Handler = _ => JsonResponse(200, """{"code": "1", "msg": "device not found"}""");

        var ex = await Assert.ThrowsExceptionAsync<SenseCAPException>(() => _client.FetchLatestReadingsAsync());
        Assert.AreEqual(SenseCAPErrorKind.Api, ex.Kind);
        Assert.AreEqual("device not found", ex.Message);
    }

    /// <summary>A non-200 HTTP response must throw SenseCAPException(Http) carrying that status code.</summary>
    [TestMethod]
    public async Task FetchLatestReadingsHTTPErrorStatus()
    {
        _handler.Handler = _ => new HttpResponseMessage(HttpStatusCode.InternalServerError) { Content = new StringContent("") };

        var ex = await Assert.ThrowsExceptionAsync<SenseCAPException>(() => _client.FetchLatestReadingsAsync());
        Assert.AreEqual(SenseCAPErrorKind.Http, ex.Kind);
        Assert.AreEqual(500, ex.HttpStatusCode);
    }

    /// <summary>A 200 response whose body isn't valid JSON must throw SenseCAPException(Decoding).</summary>
    [TestMethod]
    public async Task FetchLatestReadingsMalformedJSONThrowsDecodingError()
    {
        _handler.Handler = _ => JsonResponse(200, "not json");

        var ex = await Assert.ThrowsExceptionAsync<SenseCAPException>(() => _client.FetchLatestReadingsAsync());
        Assert.AreEqual(SenseCAPErrorKind.Decoding, ex.Kind);
    }

    /// <summary>A Rain Accumulation (4213) reading must have its raw since-reset value replaced with the computed rolling 24-hour total, via one extra FetchHistoryAsync call for that measurement.</summary>
    [TestMethod]
    public async Task FetchLatestReadingsReplacesRainAccumulationWithRollingTotal()
    {
        const string latestBody = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 999, "measurement_id": "4213", "time": "2024-01-01T00:05:00.000Z"}]}
        ]}
        """;
        const string historyBody = """
        {"code": "0", "data": {"list": [
            [[0, "4213"]],
            [[[100, "2024-01-01T00:00:00.000Z"], [102.5, "2024-01-01T00:01:00.000Z"], [105, "2024-01-01T00:02:00.000Z"]]]
        ]}}
        """;
        _handler.Handler = request =>
        {
            var isHistory = request.RequestUri?.ToString().Contains("list_telemetry_data") ?? false;
            return JsonResponse(200, isHistory ? historyBody : latestBody);
        };

        var readings = await _client.FetchLatestReadingsAsync();
        Assert.AreEqual(1, readings.Count);
        Assert.AreEqual("4213", readings[0].MeasurementID);
        Assert.AreEqual(5.0, readings[0].Value); // rolling total, not the raw 999
    }

    /// <summary>If the extra history fetch needed to compute the rolling total fails, the Rain Accumulation reading must be omitted entirely rather than showing the misleading raw since-reset value.</summary>
    [TestMethod]
    public async Task FetchLatestReadingsOmitsRainAccumulationWhenHistoryFetchFails()
    {
        const string latestBody = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 999, "measurement_id": "4213", "time": "t"}]},
            {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "t"}]}
        ]}
        """;
        _handler.Handler = request =>
        {
            var isHistory = request.RequestUri?.ToString().Contains("list_telemetry_data") ?? false;
            return isHistory
                ? new HttpResponseMessage(HttpStatusCode.InternalServerError) { Content = new StringContent("") }
                : JsonResponse(200, latestBody);
        };

        var readings = await _client.FetchLatestReadingsAsync();
        CollectionAssert.AreEqual(new[] { "4097" }, readings.Select(r => r.MeasurementID).ToArray());
    }

    /// <summary>When this cycle's reading has no Rain Accumulation measurement at all, the extra history fetch must never happen.</summary>
    [TestMethod]
    public async Task FetchLatestReadingsSkipsHistoryFetchWhenNoRainAccumulationPresent()
    {
        const string body = """
        {"code": "0", "data": [
            {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "t"}]}
        ]}
        """;
        var callCount = 0;
        _handler.Handler = _ =>
        {
            callCount++;
            return JsonResponse(200, body);
        };

        await _client.FetchLatestReadingsAsync();
        Assert.AreEqual(1, callCount);
    }

    /// <summary>A complete view_devices record must parse into a DeviceInfo with matching position and name.</summary>
    [TestMethod]
    public async Task FetchDeviceInfoParsesPositionAndName()
    {
        const string body = """
        {"code": "0", "data": [
            {"position": {"latitude": 47.6, "longitude": -122.3}, "device_name": "Backyard"}
        ]}
        """;
        _handler.Handler = _ => JsonResponse(200, body);

        var info = await _client.FetchDeviceInfoAsync();
        Assert.AreEqual(47.6, info.Position.Latitude);
        Assert.AreEqual(-122.3, info.Position.Longitude);
        Assert.AreEqual("Backyard", info.Name);
    }

    /// <summary>The FetchDeviceInfoAsync() request must be a POST with an "application/json" Content-Type header.</summary>
    [TestMethod]
    public async Task FetchDeviceInfoRequestIsPOSTWithJSONBody()
    {
        HttpRequestMessage? captured = null;
        const string body = """{"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}""";
        _handler.Handler = request =>
        {
            captured = request;
            return JsonResponse(200, body);
        };
        await _client.FetchDeviceInfoAsync();

        Assert.AreEqual(HttpMethod.Post, captured?.Method);
        Assert.AreEqual("application/json", captured?.Content?.Headers.ContentType?.MediaType);
    }

    /// <summary>A record with no device_name field must parse to a null name (not an error).</summary>
    [TestMethod]
    public async Task FetchDeviceInfoMissingNameIsNull()
    {
        const string body = """{"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}""";
        _handler.Handler = _ => JsonResponse(200, body);
        var info = await _client.FetchDeviceInfoAsync();
        Assert.IsNull(info.Name);
    }

    /// <summary>A record with no position field must throw SenseCAPException(Api) mentioning "no position on file".</summary>
    [TestMethod]
    public async Task FetchDeviceInfoMissingPositionThrowsApiError()
    {
        _handler.Handler = _ => JsonResponse(200, """{"code": "0", "data": [{}]}""");

        var ex = await Assert.ThrowsExceptionAsync<SenseCAPException>(() => _client.FetchDeviceInfoAsync());
        Assert.AreEqual(SenseCAPErrorKind.Api, ex.Kind);
        StringAssert.Contains(ex.Message, "no position on file");
    }

    /// <summary>
    /// list_telemetry_data's heterogeneous tuple-of-arrays shape must parse
    /// correctly, with points left in SenseCAP's own raw unit (unconverted
    /// — see the readings test above for why) and sorted ascending by time.
    /// </summary>
    [TestMethod]
    public async Task FetchHistoryParsesHeterogeneousShapeAndSortsAscending()
    {
        const string body = """
        {"code": "0", "data": {"list": [
            [[0, "4097"]],
            [[[10, "2024-01-01T00:02:00.000Z"], [0, "2024-01-01T00:00:00.000Z"]]]
        ]}}
        """;
        _handler.Handler = _ => JsonResponse(200, body);

        var points = await _client.FetchHistoryAsync("4097", HistoryRange.Day);
        Assert.AreEqual(2, points.Count);
        Assert.AreEqual(0, points[0].Value); // earlier timestamp first
        Assert.AreEqual(10, points[1].Value);
    }

    /// <summary>A response with no "list" data must return an empty points array rather than throwing.</summary>
    [TestMethod]
    public async Task FetchHistoryEmptyListReturnsEmptyArray()
    {
        _handler.Handler = _ => JsonResponse(200, """{"code": "0", "data": {}}""");

        var points = await _client.FetchHistoryAsync("4097", HistoryRange.Day);
        Assert.AreEqual(0, points.Count);
    }

    /// <summary>An all-measurements list_telemetry_data response must yield each measurement's min/max, merging a measurement reported on two channels, and skipping Wind Direction and Rain Accumulation (computed separately). Mirrors the iOS testParseExtremesComputesPerMeasurementRanges.</summary>
    [TestMethod]
    public void ParseExtremesComputesPerMeasurementRanges()
    {
        var body = System.Text.Encoding.UTF8.GetBytes("""
        {"code": "0", "data": {"list": [
            [[1, "4097"], [1, "4104"], [1, "4213"], [1, "4101"], [2, "4097"]],
            [
                [[20.5, "2024-01-01T00:00:00.000Z"], [18.0, "2024-01-01T00:05:00.000Z"], [22.0, "2024-01-01T00:10:00.000Z"]],
                [[3, "2024-01-01T00:00:00.000Z"], [358, "2024-01-01T00:05:00.000Z"]],
                [[100, "2024-01-01T00:00:00.000Z"], [105, "2024-01-01T00:05:00.000Z"]],
                [[101325, "2024-01-01T00:00:00.000Z"]],
                [[25.0, "2024-01-01T00:00:00.000Z"]]
            ]
        ]}}
        """);

        var extremes = SenseCAPClient.ParseExtremes(body);
        Assert.AreEqual(new ValueRange(18.0, 25.0), extremes["4097"]);
        Assert.AreEqual(new ValueRange(101325, 101325), extremes["4101"]);
        Assert.IsFalse(extremes.ContainsKey("4104"));
        Assert.IsFalse(extremes.ContainsKey("4213"));
        Assert.AreEqual(2, extremes.Count);
    }

    /// <summary>A non-"0" SenseCAP code must surface as an API error, not an empty result.</summary>
    [TestMethod]
    public void ParseExtremesApiErrorThrows()
    {
        var body = System.Text.Encoding.UTF8.GetBytes("""{"code": "11", "msg": "bad key"}""");
        Assert.ThrowsException<SenseCAPException>(() => SenseCAPClient.ParseExtremes(body));
    }

    /// <summary>ValueRange.Of must be null for no values, else the true min/max.</summary>
    [TestMethod]
    public void ValueRangeOfValues()
    {
        Assert.IsNull(ValueRange.Of([]));
        Assert.AreEqual(new ValueRange(-1.5, 7.25), ValueRange.Of([3.0, -1.5, 7.25]));
    }

    /// <summary>ParseDailySummary gives Air Temperature a 3-hour trend from the same all-measurements response (Pressure has too little history here, so none). Mirrors the iOS testParseDailySummaryComputesTrends.</summary>
    [TestMethod]
    public void ParseDailySummaryComputesTrends()
    {
        var body = Encoding.UTF8.GetBytes("""
        {"code":"0","data":{"list":[
          [[1,"4097"],[1,"4101"],[1,"4098"]],
          [[[18.0,"2026-01-01T09:00:00.000Z"],[19.0,"2026-01-01T10:30:00.000Z"],[21.5,"2026-01-01T12:00:00.000Z"]],
           [[101500,"2026-01-01T12:00:00.000Z"]],
           [[50,"2026-01-01T09:00:00.000Z"],[60,"2026-01-01T12:00:00.000Z"]]]
        ]}}
        """);
        var summary = SenseCAPClient.ParseDailySummary(body);
        Assert.AreEqual(1, summary.Trends.Count);
        Assert.AreEqual(new ValueTrend(18.0, 21.5), summary.Trends["4097"]);
        Assert.AreEqual(new ValueRange(50, 60), summary.Extremes["4098"]);
    }

    /// <summary>FetchWindRoseAsync requests Wind Direction and Wind Speed over 30 days with the rose's own 12,000 limit, and pairs the two. Mirrors the iOS testFetchWindRoseRequestsBothMeasurementsAndBins.</summary>
    [TestMethod]
    public async Task FetchWindRoseRequestsBothMeasurementsAndBins()
    {
        var queries = new System.Collections.Concurrent.ConcurrentQueue<string>();
        _handler.Handler = request =>
        {
            var query = request.RequestUri!.Query;
            queries.Enqueue(query);
            var id = query.Contains("measurement_id=4104") ? "4104" : "4105";
            var value = id == "4104" ? 180 : 5;
            return JsonResponse(200, $$$"""{"code":"0","data":{"list":[[[1,"{{{id}}}"]],[[[{{{value}}},"2024-01-01T00:00:00.000Z"]]]]}}""");
        };

        var rose = await _client.FetchWindRoseAsync(HistoryRange.Month);
        var all = queries.ToArray();
        Assert.AreEqual(2, all.Length);
        Assert.IsTrue(all.Any(q => q.Contains("measurement_id=4104")));
        Assert.IsTrue(all.Any(q => q.Contains("measurement_id=4105")));
        Assert.IsTrue(all.All(q => q.Contains("limit=12000")));
        Assert.AreEqual(1, rose.Total);
        Assert.AreEqual(8, rose.PrevailingSector); // from the south
    }
}
