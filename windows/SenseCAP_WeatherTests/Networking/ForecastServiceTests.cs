using System.Net.Http;
using System.Net;
using System.Text;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Networking;
using SenseCAP_WeatherTests.Support;

namespace SenseCAP_WeatherTests.Networking;

/// <summary>
/// Tests for ForecastService (Networking/ForecastService.cs): the
/// NWS-first, Open-Meteo-fallback behavior for both FetchHourlyAsync and
/// FetchDailyAsync.
/// </summary>
[TestClass]
public sealed class ForecastServiceTests
{
    private MockHttpMessageHandler _handler = null!;
    private ForecastService _service = null!;

    [TestInitialize]
    public void Setup()
    {
        HttpClient httpClient;
        (httpClient, _handler) = MockHttpMessageHandler.CreateClient();
        _service = new ForecastService(httpClient);
    }

    private static HttpResponseMessage JsonResponse(int status, string body) => new((HttpStatusCode)status)
    {
        Content = new StringContent(body, Encoding.UTF8, "application/json"),
    };

    private const string OpenMeteoHourlyBody = """
    {"hourly": {"time": ["2024-01-01T00:00"], "temperature_2m": [50], "weather_code": [0], "is_day": [1]}}
    """;

    /// <summary>When NWS's /points returns no coverage for a location, the request must fall through to Open-Meteo and still return data.</summary>
    [TestMethod]
    public async Task FallsBackToOpenMeteoWhenNWSHasNoCoverage()
    {
        _handler.Handler = request => request.RequestUri!.Host.Contains("weather.gov")
            ? JsonResponse(200, "{}") // no forecast URLs -> NWSException.NoForecastForLocation
            : JsonResponse(200, OpenMeteoHourlyBody);

        var periods = await _service.FetchHourlyAsync(0, 0);
        Assert.AreEqual(1, periods.Count);
        Assert.AreEqual(50, periods[0].Temperature);
    }

    /// <summary>When NWS succeeds, Open-Meteo must never be consulted.</summary>
    [TestMethod]
    public async Task UsesNWSWhenItSucceeds()
    {
        var openMeteoWasCalled = false;
        _handler.Handler = request =>
        {
            if (request.RequestUri!.Host.Contains("weather.gov"))
            {
                return request.RequestUri.AbsolutePath.Contains("/points/")
                    ? JsonResponse(200, """{"properties": {"forecast": "https://api.weather.gov/f", "forecastHourly": "https://api.weather.gov/fh"}}""")
                    : JsonResponse(200, """{"properties": {"periods": [{"startTime": "2024-01-01T00:00:00-05:00", "isDaytime": true, "shortForecast": "Sunny", "temperature": 68, "temperatureUnit": "F"}]}}""");
            }
            openMeteoWasCalled = true;
            return JsonResponse(200, OpenMeteoHourlyBody);
        };

        var periods = await _service.FetchHourlyAsync(47.6, -122.3);
        Assert.AreEqual(68, periods[0].Temperature);
        Assert.IsFalse(openMeteoWasCalled);
    }
}
