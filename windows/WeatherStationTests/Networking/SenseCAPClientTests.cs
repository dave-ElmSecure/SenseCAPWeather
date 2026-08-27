using System.Net.Http;
using System.Net;
using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using WeatherStation.Models;
using WeatherStation.Networking;
using WeatherStationTests.Support;

namespace WeatherStationTests.Networking;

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
}
