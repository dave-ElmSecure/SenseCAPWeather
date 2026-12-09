using System.Net.Http;
using System.Globalization;
using System.Net.Http.Headers;
using System.Text.Json;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Networking;

/// <summary>Which failure mode an <see cref="NWSException"/> represents.</summary>
public enum NWSErrorKind
{
    /// <summary>NWS responded with a non-200 HTTP status.</summary>
    Http,
    /// <summary>The request couldn't be completed at all (network-level failure).</summary>
    Network,
    /// <summary>The response wasn't shaped the way this client expects.</summary>
    MalformedResponse,
    /// <summary>NWS's /points response had no forecast URLs for the requested coordinate (typically: the location is outside NWS's US-only coverage).</summary>
    NoForecastForLocation,
}

/// <summary>Thrown by <see cref="NWSClient"/>'s methods on any request/response failure.</summary>
public sealed class NWSException : Exception
{
    public NWSErrorKind Kind { get; }
    public int? HttpStatusCode { get; }

    private NWSException(NWSErrorKind kind, string message, int? httpStatusCode = null, Exception? inner = null)
        : base(message, inner)
    {
        Kind = kind;
        HttpStatusCode = httpStatusCode;
    }

    public static NWSException Http(int statusCode) =>
        new(NWSErrorKind.Http, Loc.F("National Weather Service returned HTTP {0}.", statusCode), statusCode);

    public static NWSException Network(Exception inner) =>
        new(NWSErrorKind.Network, Loc.F("Could not reach the National Weather Service: {0}", inner.Message), inner: inner);

    public static NWSException MalformedResponse() =>
        new(NWSErrorKind.MalformedResponse, Loc.T("National Weather Service returned an unexpected response shape."));

    public static NWSException NoForecastForLocation() =>
        new(NWSErrorKind.NoForecastForLocation, Loc.T("National Weather Service did not return forecast URLs for this location."));
}

/// <summary>
/// National Weather Service (api.weather.gov) forecast — mirrors
/// apache/cgi-bin/_forecast.py. Free, no API key, **US-only** — callers
/// don't use this directly; <see cref="ForecastService"/> wraps it with an
/// <see cref="OpenMeteoForecastClient"/> fallback for locations (or NWS
/// outages) this can't serve. Views/ForecastView.xaml.cs sources
/// coordinates from the station's own SenseCAP position (see
/// <see cref="DevicePosition"/>); Views/LocalForecastView.xaml.cs sources
/// them from the PC's own location instead (see <see cref="LocationProvider"/>)
/// — this client itself is agnostic to which.
/// </summary>
public sealed class NWSClient
{
    /// <summary>Base URL for every National Weather Service API call in this client.</summary>
    private const string Host = "https://api.weather.gov";
    // NWS asks API consumers to identify themselves; mirrors _forecast.py's USER_AGENT.
    /// <summary>Identifies this app to NWS in every request's User-Agent header.</summary>
    private const string UserAgent = "SenseCAP_WeatherApp-Windows/1.0 (self-hosted personal weather dashboard)";
    /// <summary>The HttpClient used to perform requests — real callers use the shared default; tests inject one built on a stub <see cref="HttpMessageHandler"/>.</summary>
    private readonly HttpClient _httpClient;

    /// <param name="httpClient">Client to perform requests on. Defaults to a shared instance.</param>
    public NWSClient(HttpClient? httpClient = null)
    {
        _httpClient = httpClient ?? SharedHttpClient.Instance;
    }

    /// <summary>
    /// Fetches the next <paramref name="hours"/> hourly forecast periods for a coordinate.
    /// </summary>
    /// <param name="latitude">Location latitude, decimal degrees.</param>
    /// <param name="longitude">Location longitude, decimal degrees.</param>
    /// <param name="hours">How many upcoming hourly periods to return. Defaults to 24.</param>
    /// <returns>Up to <paramref name="hours"/> hourly forecast periods, in chronological order.</returns>
    /// <exception cref="NWSException">On any request/response failure, including <see cref="NWSErrorKind.NoForecastForLocation"/> for out-of-coverage coordinates.</exception>
    public async Task<IReadOnlyList<HourlyForecastPeriod>> FetchHourlyAsync(
        double latitude, double longitude, int hours = 24, CancellationToken cancellationToken = default)
    {
        var urls = await GridUrlsAsync(latitude, longitude, cancellationToken).ConfigureAwait(false);
        var periods = await PeriodsAsync(urls.Hourly, cancellationToken).ConfigureAwait(false);

        var result = new List<HourlyForecastPeriod>();
        foreach (var period in periods)
        {
            if (!period.TryGetProperty("startTime", out var startTimeElement) || startTimeElement.ValueKind != JsonValueKind.String
                || !DateTimeOffset.TryParse(startTimeElement.GetString(), CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out var time))
            {
                continue;
            }
            var isDaytime = GetBool(period, "isDaytime") ?? true;
            var shortForecast = GetString(period, "shortForecast") ?? "";
            int? pop = null;
            if (period.TryGetProperty("probabilityOfPrecipitation", out var popObject) && popObject.ValueKind == JsonValueKind.Object
                && popObject.TryGetProperty("value", out var popValue) && popValue.ValueKind == JsonValueKind.Number)
            {
                pop = popValue.GetInt32();
            }

            result.Add(new HourlyForecastPeriod(
                time,
                GetInt(period, "temperature"),
                GetString(period, "temperatureUnit") ?? "F",
                WeatherIconKeyExtensions.ForCondition(shortForecast, isDaytime),
                shortForecast,
                pop,
                GetString(period, "windSpeed"),
                GetString(period, "windDirection"),
                GetString(period, "windGust")));

            if (result.Count >= hours)
            {
                break;
            }
        }
        return result;
    }

    /// <summary>Accumulates one calendar date's day/night period data while <see cref="FetchDailyAsync"/> walks NWS's periods, before being converted to a <see cref="DailyForecastPeriod"/>.</summary>
    private sealed class Bucket
    {
        /// <summary>Anchor timestamp for this calendar date (the day period's start time, or the night period's if no day period exists yet).</summary>
        public DateTimeOffset Date;
        public int? High;
        public int? Low;
        public string Unit = "F";
        public WeatherIconKey? IconKey;
        public string ShortForecast = "";
        public string? WindSpeed;
        public string? WindDirection;
        public string? WindGust;
    }

    /// <summary>
    /// Fetches the next <paramref name="days"/> calendar days of daily
    /// (high/low) forecast for a coordinate, pairing NWS's day/night periods.
    /// </summary>
    /// <param name="latitude">Location latitude, decimal degrees.</param>
    /// <param name="longitude">Location longitude, decimal degrees.</param>
    /// <param name="days">How many upcoming calendar dates to return. Defaults to 7.</param>
    /// <returns>Up to <paramref name="days"/> daily forecast entries, in chronological order.</returns>
    /// <exception cref="NWSException">On any request/response failure, including <see cref="NWSErrorKind.NoForecastForLocation"/> for out-of-coverage coordinates.</exception>
    public async Task<IReadOnlyList<DailyForecastPeriod>> FetchDailyAsync(
        double latitude, double longitude, int days = 7, CancellationToken cancellationToken = default)
    {
        var urls = await GridUrlsAsync(latitude, longitude, cancellationToken).ConfigureAwait(false);
        var periods = await PeriodsAsync(urls.Forecast, cancellationToken).ConfigureAwait(false);

        var buckets = new Dictionary<string, Bucket>();
        var order = new List<string>();

        foreach (var period in periods)
        {
            if (!period.TryGetProperty("startTime", out var startTimeElement) || startTimeElement.ValueKind != JsonValueKind.String)
            {
                continue;
            }
            var startTime = startTimeElement.GetString()!;
            if (!DateTimeOffset.TryParse(startTime, CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out var time))
            {
                continue;
            }
            // NWS's startTime carries its own UTC offset, which for a fixed
            // station is effectively already local time — the leading 10
            // characters (YYYY-MM-DD) group periods by calendar date the
            // same way date_key = start[:10] does in _forecast.py.
            var dateKey = startTime[..10];
            var isDaytime = GetBool(period, "isDaytime") ?? true;
            var shortForecast = GetString(period, "shortForecast") ?? "";
            var temperature = GetInt(period, "temperature");
            var unit = GetString(period, "temperatureUnit") ?? "F";

            if (!buckets.TryGetValue(dateKey, out var bucket))
            {
                bucket = new Bucket { Date = time };
                buckets[dateKey] = bucket;
                order.Add(dateKey);
            }

            var windSpeed = GetString(period, "windSpeed");
            var windDirection = GetString(period, "windDirection");
            var windGust = GetString(period, "windGust");

            if (isDaytime)
            {
                bucket.High = temperature;
                bucket.Unit = unit;
                bucket.IconKey = WeatherIconKeyExtensions.ForCondition(shortForecast, true);
                bucket.ShortForecast = shortForecast;
                bucket.WindSpeed = windSpeed;
                bucket.WindDirection = windDirection;
                bucket.WindGust = windGust;
            }
            else
            {
                bucket.Low = temperature;
                // Only night data so far (e.g. "Tonight" as the first period).
                if (bucket.IconKey == null)
                {
                    bucket.Unit = unit;
                    bucket.IconKey = WeatherIconKeyExtensions.ForCondition(shortForecast, false);
                    bucket.ShortForecast = shortForecast;
                    bucket.WindSpeed = windSpeed;
                    bucket.WindDirection = windDirection;
                    bucket.WindGust = windGust;
                }
            }
        }

        var result = new List<DailyForecastPeriod>();
        foreach (var key in order)
        {
            if (result.Count >= days)
            {
                break;
            }
            var bucket = buckets[key];
            result.Add(new DailyForecastPeriod(
                bucket.Date, bucket.High, bucket.Low, bucket.Unit, bucket.IconKey ?? WeatherIconKey.Sun,
                bucket.ShortForecast, bucket.WindSpeed, bucket.WindDirection, bucket.WindGust));
        }
        return result;
    }

    /// <summary>
    /// Fetches and extracts the <c>properties.periods</c> array from one NWS forecast-grid URL.
    /// </summary>
    /// <param name="url">The forecast or forecastHourly URL to fetch.</param>
    /// <returns>The raw period elements.</returns>
    /// <exception cref="NWSException"><see cref="NWSErrorKind.MalformedResponse"/> if the expected fields are missing.</exception>
    private async Task<List<JsonElement>> PeriodsAsync(string url, CancellationToken cancellationToken)
    {
        using var document = await FetchJsonAsync(url, cancellationToken).ConfigureAwait(false);
        var root = document.RootElement;
        if (!root.TryGetProperty("properties", out var properties) || properties.ValueKind != JsonValueKind.Object
            || !properties.TryGetProperty("periods", out var periods) || periods.ValueKind != JsonValueKind.Array)
        {
            throw NWSException.MalformedResponse();
        }
        // .Clone() each element — the JsonDocument backing `root` is
        // disposed when this method returns (the `using` above), but
        // FetchHourlyAsync/FetchDailyAsync consume this list afterwards;
        // a JsonElement is only a view into its parent document's buffer,
        // so without cloning, every property access after disposal would
        // throw ObjectDisposedException.
        return [.. periods.EnumerateArray().Select(element => element.Clone())];
    }

    /// <summary>
    /// NWS forecasts are served per grid cell, not raw lat/lon — /points maps
    /// a coordinate to its office + grid forecast URLs. Called fresh each
    /// time (once per <see cref="FetchHourlyAsync"/>/<see cref="FetchDailyAsync"/>
    /// call), same as _grid_urls() in _forecast.py — neither side caches it.
    /// </summary>
    /// <param name="latitude">Location latitude, decimal degrees.</param>
    /// <param name="longitude">Location longitude, decimal degrees.</param>
    /// <returns>The daily (<c>forecast</c>) and hourly (<c>hourly</c>) grid URLs for this coordinate's grid cell.</returns>
    /// <exception cref="NWSException"><see cref="NWSErrorKind.NoForecastForLocation"/> if either URL is missing (out-of-coverage coordinate).</exception>
    private async Task<(string Forecast, string Hourly)> GridUrlsAsync(double latitude, double longitude, CancellationToken cancellationToken)
    {
        var pointsUrl = $"{Host}/points/{latitude.ToString(CultureInfo.InvariantCulture)},{longitude.ToString(CultureInfo.InvariantCulture)}";
        using var document = await FetchJsonAsync(pointsUrl, cancellationToken).ConfigureAwait(false);
        var root = document.RootElement;
        if (!root.TryGetProperty("properties", out var properties) || properties.ValueKind != JsonValueKind.Object
            || !properties.TryGetProperty("forecast", out var forecastElement) || forecastElement.ValueKind != JsonValueKind.String
            || !properties.TryGetProperty("forecastHourly", out var hourlyElement) || hourlyElement.ValueKind != JsonValueKind.String)
        {
            throw NWSException.NoForecastForLocation();
        }
        return (forecastElement.GetString()!, hourlyElement.GetString()!);
    }

    /// <summary>
    /// GETs one NWS URL and parses its JSON response body.
    /// </summary>
    /// <param name="url">The URL to fetch.</param>
    /// <returns>The parsed top-level JSON document (caller disposes it).</returns>
    /// <exception cref="OperationCanceledException">If the request was cancelled.</exception>
    /// <exception cref="NWSException"><see cref="NWSErrorKind.Network"/> for any other transport failure, <see cref="NWSErrorKind.MalformedResponse"/> if the response isn't parseable JSON, <see cref="NWSErrorKind.Http"/> for a non-200 status.</exception>
    private async Task<JsonDocument> FetchJsonAsync(string url, CancellationToken cancellationToken)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, url);
        request.Headers.UserAgent.ParseAdd(UserAgent);
        request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/geo+json"));

        HttpResponseMessage response;
        try
        {
            response = await _httpClient.SendAsync(request, cancellationToken).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (Exception ex)
        {
            throw NWSException.Network(ex);
        }

        using var _ = response;
        if (!response.IsSuccessStatusCode)
        {
            throw NWSException.Http((int)response.StatusCode);
        }
        var data = await response.Content.ReadAsByteArrayAsync(cancellationToken).ConfigureAwait(false);
        try
        {
            return JsonDocument.Parse(data);
        }
        catch (JsonException)
        {
            throw NWSException.MalformedResponse();
        }
    }

    private static string? GetString(JsonElement element, string property) =>
        element.TryGetProperty(property, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() : null;

    private static int? GetInt(JsonElement element, string property) =>
        element.TryGetProperty(property, out var value) && value.ValueKind == JsonValueKind.Number ? value.GetInt32() : null;

    private static bool? GetBool(JsonElement element, string property) =>
        element.TryGetProperty(property, out var value) && (value.ValueKind == JsonValueKind.True || value.ValueKind == JsonValueKind.False)
            ? value.GetBoolean()
            : null;
}
