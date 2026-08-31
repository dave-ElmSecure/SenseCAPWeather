using System.Net.Http;
using System.Net;
using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_WeatherTests.Support;

namespace SenseCAP_WeatherTests.Networking;

/// <summary>
/// Tests for OpenMeteoForecastClient (Networking/OpenMeteoForecastClient.cs),
/// against a mocked HttpClient: hourly/daily parallel-array parsing, WMO
/// weather-code -> icon/shortForecast translation, and gust-vs-sustained
/// wind-text formatting.
/// </summary>
[TestClass]
public sealed class OpenMeteoForecastClientTests
{
    private MockHttpMessageHandler _handler = null!;
    private OpenMeteoForecastClient _client = null!;

    [TestInitialize]
    public void Setup()
    {
        HttpClient httpClient;
        (httpClient, _handler) = MockHttpMessageHandler.CreateClient();
        _client = new OpenMeteoForecastClient(httpClient);
    }

    private static HttpResponseMessage JsonResponse(string body) => new(HttpStatusCode.OK)
    {
        Content = new StringContent(body, Encoding.UTF8, "application/json"),
    };

    /// <summary>Hourly parallel arrays must zip into HourlyForecastPeriods, with the WMO code translated to an icon/shortForecast.</summary>
    [TestMethod]
    public async Task FetchHourlyParsesParallelArrays()
    {
        const string body = """
        {"hourly": {
            "time": ["2024-01-01T00:00"],
            "temperature_2m": [68],
            "weather_code": [95],
            "is_day": [1],
            "precipitation_probability": [40],
            "wind_speed_10m": [10],
            "wind_gusts_10m": [25],
            "wind_direction_10m": [270]
        }}
        """;
        _handler.Handler = _ => JsonResponse(body);

        var periods = await _client.FetchHourlyAsync(47.6, -122.3);
        Assert.AreEqual(1, periods.Count);
        Assert.AreEqual(68, periods[0].Temperature);
        Assert.AreEqual(WeatherIconKey.Storm, periods[0].IconKey);
        Assert.AreEqual("Thunderstorm", periods[0].ShortForecast);
        Assert.AreEqual(40, periods[0].Pop);
        Assert.AreEqual("W", periods[0].WindDirection);
        Assert.AreEqual("10 mph", periods[0].WindSpeed);
        Assert.AreEqual("25 mph", periods[0].WindGust); // 25 - 10 = 15 >= 10 margin
    }

    /// <summary>A gust within 10 mph of the sustained speed must be omitted (Open-Meteo always reports a gust value, even a calm one).</summary>
    [TestMethod]
    public async Task GustCloseToSustainedIsOmitted()
    {
        const string body = """
        {"hourly": {
            "time": ["2024-01-01T00:00"], "temperature_2m": [68], "weather_code": [0], "is_day": [1],
            "wind_speed_10m": [10], "wind_gusts_10m": [12]
        }}
        """;
        _handler.Handler = _ => JsonResponse(body);

        var periods = await _client.FetchHourlyAsync(47.6, -122.3);
        Assert.IsNull(periods[0].WindGust);
    }

    /// <summary>Daily parallel arrays must zip into DailyForecastPeriods with high/low from the max/min arrays.</summary>
    [TestMethod]
    public async Task FetchDailyParsesParallelArrays()
    {
        const string body = """
        {"daily": {
            "time": ["2024-01-01"],
            "temperature_2m_max": [75],
            "temperature_2m_min": [55],
            "weather_code": [0]
        }}
        """;
        _handler.Handler = _ => JsonResponse(body);

        var days = await _client.FetchDailyAsync(47.6, -122.3);
        Assert.AreEqual(1, days.Count);
        Assert.AreEqual(75, days[0].High);
        Assert.AreEqual(55, days[0].Low);
        Assert.AreEqual(WeatherIconKey.Sun, days[0].IconKey);
    }
}
