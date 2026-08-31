using System.Net.Http;
using System.Net;
using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_WeatherTests.Support;

namespace SenseCAP_WeatherTests.Networking;

/// <summary>
/// Tests for NWSClient (Networking/NWSClient.cs), against a mocked
/// HttpClient: the /points -> grid-URL indirection, hourly/daily period
/// parsing (including day/night pairing), and the no-coverage error path.
/// </summary>
[TestClass]
public sealed class NWSClientTests
{
    private MockHttpMessageHandler _handler = null!;
    private NWSClient _client = null!;

    [TestInitialize]
    public void Setup()
    {
        HttpClient httpClient;
        (httpClient, _handler) = MockHttpMessageHandler.CreateClient();
        _client = new NWSClient(httpClient);
    }

    private static HttpResponseMessage JsonResponse(int status, string body) => new((HttpStatusCode)status)
    {
        Content = new StringContent(body, Encoding.UTF8, "application/json"),
    };

    private const string PointsBody = """
    {"properties": {"forecast": "https://api.weather.gov/gridpoints/X/1,1/forecast", "forecastHourly": "https://api.weather.gov/gridpoints/X/1,1/forecast/hourly"}}
    """;

    /// <summary>FetchHourlyAsync must resolve the coordinate via /points, then parse the hourly grid's periods.</summary>
    [TestMethod]
    public async Task FetchHourlyResolvesGridThenParsesPeriods()
    {
        const string hourlyBody = """
        {"properties": {"periods": [
            {"startTime": "2024-01-01T00:00:00-05:00", "isDaytime": true, "shortForecast": "Sunny",
             "temperature": 68, "temperatureUnit": "F", "windSpeed": "5 mph", "windDirection": "NW"}
        ]}}
        """;
        _handler.Handler = request => JsonResponse(200, request.RequestUri!.AbsolutePath.Contains("hourly") ? hourlyBody : PointsBody);

        var periods = await _client.FetchHourlyAsync(47.6, -122.3);
        Assert.AreEqual(1, periods.Count);
        Assert.AreEqual(68, periods[0].Temperature);
        Assert.AreEqual("Sunny", periods[0].ShortForecast);
        Assert.AreEqual(WeatherIconKey.Sun, periods[0].IconKey);
    }

    /// <summary>FetchDailyAsync must pair a day period and its following night period into one DailyForecastPeriod (high from day, low from night).</summary>
    [TestMethod]
    public async Task FetchDailyPairsDayAndNightPeriods()
    {
        const string dailyBody = """
        {"properties": {"periods": [
            {"startTime": "2024-01-01T06:00:00-05:00", "isDaytime": true, "shortForecast": "Sunny", "temperature": 70, "temperatureUnit": "F"},
            {"startTime": "2024-01-01T18:00:00-05:00", "isDaytime": false, "shortForecast": "Clear", "temperature": 50, "temperatureUnit": "F"}
        ]}}
        """;
        _handler.Handler = request => JsonResponse(200, request.RequestUri!.AbsolutePath.StartsWith("/points/") ? PointsBody : dailyBody);

        var days = await _client.FetchDailyAsync(47.6, -122.3);
        Assert.AreEqual(1, days.Count);
        Assert.AreEqual(70, days[0].High);
        Assert.AreEqual(50, days[0].Low);
    }

    /// <summary>A /points response with no forecast URLs must throw NWSException(NoForecastForLocation).</summary>
    [TestMethod]
    public async Task NoForecastUrlsThrowsNoForecastForLocation()
    {
        _handler.Handler = _ => JsonResponse(200, "{}");

        var ex = await Assert.ThrowsExceptionAsync<NWSException>(() => _client.FetchHourlyAsync(0, 0));
        Assert.AreEqual(NWSErrorKind.NoForecastForLocation, ex.Kind);
    }

    /// <summary>A non-200 status from any NWS request must throw NWSException(Http) with that status code.</summary>
    [TestMethod]
    public async Task HttpErrorStatusThrows()
    {
        _handler.Handler = _ => new HttpResponseMessage(HttpStatusCode.ServiceUnavailable) { Content = new StringContent("") };

        var ex = await Assert.ThrowsExceptionAsync<NWSException>(() => _client.FetchHourlyAsync(0, 0));
        Assert.AreEqual(NWSErrorKind.Http, ex.Kind);
        Assert.AreEqual(503, ex.HttpStatusCode);
    }
}
