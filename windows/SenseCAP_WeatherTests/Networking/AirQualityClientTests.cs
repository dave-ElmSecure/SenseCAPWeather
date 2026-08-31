using System.Net.Http;
using System.Net;
using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Networking;
using SenseCAP_WeatherTests.Support;
using HistoryRange = SenseCAP_Weather.Models.HistoryRange;

namespace SenseCAP_WeatherTests.Networking;

/// <summary>
/// Tests for AirQualityClient (Networking/AirQualityClient.cs), against a
/// mocked HttpClient: current-reading parsing, forecast hourly/daily-max
/// bucketing, and history-range trimming.
/// </summary>
[TestClass]
public sealed class AirQualityClientTests
{
    private MockHttpMessageHandler _handler = null!;
    private AirQualityClient _client = null!;

    [TestInitialize]
    public void Setup()
    {
        HttpClient httpClient;
        (httpClient, _handler) = MockHttpMessageHandler.CreateClient();
        _client = new AirQualityClient(httpClient);
    }

    private static HttpResponseMessage JsonResponse(string body) => new(HttpStatusCode.OK)
    {
        Content = new StringContent(body, Encoding.UTF8, "application/json"),
    };

    /// <summary>FetchCurrentAsync must parse the AQI/PM2.5/PM10/time fields from the "current" block.</summary>
    [TestMethod]
    public async Task FetchCurrentParsesReading()
    {
        const string body = """{"current": {"time": "2024-01-01T00:00", "us_aqi": 62, "pm2_5": 14.7, "pm10": 15.3}}""";
        _handler.Handler = _ => JsonResponse(body);

        var reading = await _client.FetchCurrentAsync(47.6, -122.3);
        Assert.AreEqual(62, reading.Aqi);
        Assert.AreEqual(14.7, reading.Pm2_5);
        Assert.AreEqual(15.3, reading.Pm10);
    }

    /// <summary>FetchForecastAsync must bucket hourly values by epoch-ms and track each UTC calendar date's max AQI.</summary>
    [TestMethod]
    public async Task FetchForecastBucketsDailyMax()
    {
        const string body = """
        {"hourly": {"time": ["2024-01-01T00:00", "2024-01-01T12:00"], "us_aqi": [40, 90]}}
        """;
        _handler.Handler = _ => JsonResponse(body);

        var forecast = await _client.FetchForecastAsync(47.6, -122.3, TimeZoneInfo.Utc);
        Assert.AreEqual(90, forecast.DailyAqi(DateTimeOffset.Parse("2024-01-01T06:00:00Z"), TimeZoneInfo.Utc));
    }

    /// <summary>FetchHistoryAsync must trim results to the requested range's window even when Open-Meteo returns extra padding days.</summary>
    [TestMethod]
    public async Task FetchHistoryTrimsToWindow()
    {
        var farPast = DateTimeOffset.UtcNow.AddDays(-10).ToString("yyyy-MM-ddTHH:mm");
        var recent = DateTimeOffset.UtcNow.AddHours(-1).ToString("yyyy-MM-ddTHH:mm");
        var body = "{\"hourly\": {\"time\": [\"" + farPast + "\", \"" + recent + "\"], \"us_aqi\": [10, 20]}}";
        _handler.Handler = _ => JsonResponse(body);

        var points = await _client.FetchHistoryAsync(47.6, -122.3, HistoryRange.Day);
        Assert.AreEqual(1, points.Count); // the 10-day-old point falls outside the 24h window
        Assert.AreEqual(20, points[0].Value);
    }
}
