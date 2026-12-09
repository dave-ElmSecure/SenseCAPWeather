using System.Net.Http;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_WeatherTests.Support;

namespace SenseCAP_WeatherTests.Networking;

/// <summary>
/// Tests for NWSAlertsClient (Networking/NWSAlertsClient.cs), against a
/// mocked HttpClient: the request URL and headers, a normal response, the
/// out-of-coverage HTTP 400 (no alerts, not an error), and other failures.
/// </summary>
[TestClass]
public sealed class NWSAlertsClientTests
{
    /// <summary>The stub handler each test scripts.</summary>
    private MockHttpMessageHandler _handler = null!;
    /// <summary>The client under test.</summary>
    private NWSAlertsClient _client = null!;

    /// <summary>A one-alert response that ends far in the future.</summary>
    private const string OneAlertBody = """
    {"features": [{"properties": {"event": "Wind Advisory", "headline": "h", "severity": "Severe", "ends": "2099-01-01T00:00:00+00:00"}}]}
    """;

    /// <summary>Creates a fresh client backed by a mocked HttpClient for each test.</summary>
    [TestInitialize]
    public void Setup()
    {
        HttpClient httpClient;
        (httpClient, _handler) = MockHttpMessageHandler.CreateClient();
        _client = new NWSAlertsClient(httpClient);
    }

    /// <summary>The URL asks for actual alerts at the rounded point.</summary>
    [TestMethod]
    public void AlertsUrlRoundsThePoint()
    {
        Assert.AreEqual("https://api.weather.gov/alerts/active?point=47.1235,-122.9877&status=actual",
            NWSAlertsClient.AlertsUrl(47.123456, -122.987654));
    }

    /// <summary>A 200 response is normalized, and the request carries NWS's required User-Agent and the GeoJSON Accept header.</summary>
    [TestMethod]
    public async Task FetchActiveParsesAlertsAndSendsHeaders()
    {
        HttpRequestMessage? seen = null;
        _handler.Handler = request =>
        {
            seen = request;
            return new HttpResponseMessage(System.Net.HttpStatusCode.OK) { Content = new StringContent(OneAlertBody) };
        };
        var alerts = await _client.FetchActiveAsync(47.6, -122.3);
        Assert.AreEqual(1, alerts.Count);
        Assert.AreEqual(NWSAlertSeverity.Severe, alerts[0].Severity);
        StringAssert.Contains(seen!.Headers.UserAgent.ToString(), "SenseCAP_WeatherApp");
        Assert.AreEqual("application/geo+json", seen.Headers.Accept.Single().MediaType);
    }

    /// <summary>NWS's 400 for a point outside its coverage means no alerts, not an error.</summary>
    [TestMethod]
    public async Task OutOfCoverageReturnsNoAlerts()
    {
        _handler.RespondWith(400, "{\"detail\": \"out of bounds\"}");
        var alerts = await _client.FetchActiveAsync(51.5, -0.1);
        Assert.AreEqual(0, alerts.Count);
    }

    /// <summary>Any other non-200 status throws an Http NWSException with that status.</summary>
    [TestMethod]
    public async Task ServerErrorThrows()
    {
        _handler.RespondWith(503, "");
        var ex = await Assert.ThrowsExceptionAsync<NWSException>(() => _client.FetchActiveAsync(47.6, -122.3));
        Assert.AreEqual(NWSErrorKind.Http, ex.Kind);
        Assert.AreEqual(503, ex.HttpStatusCode);
    }
}
