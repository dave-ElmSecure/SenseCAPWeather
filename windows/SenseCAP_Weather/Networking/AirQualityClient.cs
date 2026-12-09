using System.Net.Http;
using System.Globalization;
using System.Net.Http.Headers;
using System.Text.Json;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Networking;

/// <summary>Which failure mode an <see cref="AirQualityException"/> represents.</summary>
public enum AirQualityErrorKind
{
    Http,
    Network,
    MalformedResponse,
}

/// <summary>Thrown by <see cref="AirQualityClient"/>'s methods on any request/response failure.</summary>
public sealed class AirQualityException : Exception
{
    public AirQualityErrorKind Kind { get; }
    public int? HttpStatusCode { get; }

    private AirQualityException(AirQualityErrorKind kind, string message, int? httpStatusCode = null, Exception? inner = null)
        : base(message, inner)
    {
        Kind = kind;
        HttpStatusCode = httpStatusCode;
    }

    public static AirQualityException Http(int statusCode) =>
        new(AirQualityErrorKind.Http, Loc.F("Open-Meteo returned HTTP {0}.", statusCode), statusCode);

    public static AirQualityException Network(Exception inner) =>
        new(AirQualityErrorKind.Network, Loc.F("Could not reach Open-Meteo: {0}", inner.Message), inner: inner);

    public static AirQualityException MalformedResponse() =>
        new(AirQualityErrorKind.MalformedResponse, Loc.T("Open-Meteo returned an unexpected response shape."));
}

/// <summary>
/// Open-Meteo Air Quality API (https://open-meteo.com/en/docs/air-quality-api)
/// — free, no API key, global coverage. Mirrors apache/cgi-bin/_air_quality.py:
/// SenseCAP has no air-quality sensor data, so (like that Python module)
/// this talks to an external, location-based source directly instead.
/// </summary>
public sealed class AirQualityClient
{
    /// <summary>Open-Meteo air-quality API base URL used by every request in this client.</summary>
    private const string Host = "https://air-quality-api.open-meteo.com/v1/air-quality";
    /// <summary>The HttpClient used to perform requests — real callers use the shared default; tests inject one built on a stub <see cref="HttpMessageHandler"/>.</summary>
    private readonly HttpClient _httpClient;

    /// <param name="httpClient">Client to perform requests on. Defaults to a shared instance.</param>
    public AirQualityClient(HttpClient? httpClient = null)
    {
        _httpClient = httpClient ?? SharedHttpClient.Instance;
    }

    /// <summary>range -> (span, `past_days` to request). past_days is padded a day beyond the span so the [now - span, now] window is always fully covered regardless of Open-Meteo's own day-boundary bucketing; results are trimmed to the exact window client-side. Same values as HISTORY_RANGES in _air_quality.py.</summary>
    private static (TimeSpan Span, int PastDays) HistoryWindow(HistoryRange range) => range switch
    {
        HistoryRange.Day => (TimeSpan.FromHours(24), 2),
        HistoryRange.Week => (TimeSpan.FromDays(7), 8),
        HistoryRange.Month => (TimeSpan.FromDays(30), 31),
        _ => throw new ArgumentOutOfRangeException(nameof(range)),
    };

    /// <summary>
    /// Fetches the current AQI/PM reading for a coordinate.
    /// </summary>
    /// <exception cref="AirQualityException">On any request/response failure.</exception>
    public async Task<AirQualityReading> FetchCurrentAsync(double latitude, double longitude, CancellationToken cancellationToken = default)
    {
        using var document = await FetchAsync(new Dictionary<string, string>
        {
            ["latitude"] = latitude.ToString(CultureInfo.InvariantCulture),
            ["longitude"] = longitude.ToString(CultureInfo.InvariantCulture),
            ["current"] = "us_aqi,pm2_5,pm10",
        }, cancellationToken).ConfigureAwait(false);

        var root = document.RootElement;
        if (!root.TryGetProperty("current", out var current) || current.ValueKind != JsonValueKind.Object
            || !current.TryGetProperty("us_aqi", out var aqiElement) || aqiElement.ValueKind != JsonValueKind.Number
            || !current.TryGetProperty("time", out var timeElement) || timeElement.ValueKind != JsonValueKind.String
            || !TryParseNaiveTime(timeElement.GetString(), out var time))
        {
            throw AirQualityException.MalformedResponse();
        }

        double? pm25 = current.TryGetProperty("pm2_5", out var pm25Element) && pm25Element.ValueKind == JsonValueKind.Number
            ? pm25Element.GetDouble() : null;
        double? pm10 = current.TryGetProperty("pm10", out var pm10Element) && pm10Element.ValueKind == JsonValueKind.Number
            ? pm10Element.GetDouble() : null;

        return new AirQualityReading(aqiElement.GetInt32(), pm25, pm10, time);
    }

    /// <summary>
    /// AQI figures for use alongside the NWS forecast on Views/ForecastView
    /// — mirrors get_air_quality_forecast() in _air_quality.py. Deliberately
    /// uncached, same as the Apache side (a multi-point forecast has no
    /// single "the data" timestamp to key a cache entry's freshness off of).
    /// </summary>
    /// <param name="timeZone">Timezone used to bucket the daily-max values by local calendar date. Defaults to the machine's local timezone.</param>
    /// <returns>Hourly and daily-max AQI figures for the next 7 days (Open-Meteo's own AQI forecast horizon may cover fewer).</returns>
    /// <exception cref="AirQualityException">On any request/response failure.</exception>
    public async Task<AQIForecast> FetchForecastAsync(
        double latitude, double longitude, TimeZoneInfo? timeZone = null, CancellationToken cancellationToken = default)
    {
        using var document = await FetchAsync(new Dictionary<string, string>
        {
            ["latitude"] = latitude.ToString(CultureInfo.InvariantCulture),
            ["longitude"] = longitude.ToString(CultureInfo.InvariantCulture),
            ["hourly"] = "us_aqi",
            ["forecast_days"] = "7",
            ["timezone"] = "UTC",
        }, cancellationToken).ConfigureAwait(false);

        var root = document.RootElement;
        if (!root.TryGetProperty("hourly", out var hourly) || hourly.ValueKind != JsonValueKind.Object
            || !hourly.TryGetProperty("time", out var timesElement) || timesElement.ValueKind != JsonValueKind.Array
            || !hourly.TryGetProperty("us_aqi", out var valuesElement) || valuesElement.ValueKind != JsonValueKind.Array)
        {
            throw AirQualityException.MalformedResponse();
        }

        var hourlyByEpoch = new Dictionary<long, int>();
        var dailyMax = new Dictionary<string, int>();
        foreach (var (timeString, rawValue) in Zip(timesElement, valuesElement))
        {
            if (rawValue.ValueKind != JsonValueKind.Number || !TryParseNaiveTime(timeString, out var date))
            {
                continue;
            }
            var value = rawValue.GetInt32();
            var epochMs = date.ToUnixTimeMilliseconds();
            hourlyByEpoch[epochMs] = value;
            var dateKey = AQIForecast.DateKey(date, timeZone);
            dailyMax[dateKey] = dailyMax.TryGetValue(dateKey, out var existing) ? Math.Max(existing, value) : value;
        }

        return new AQIForecast(hourlyByEpoch, dailyMax);
    }

    /// <summary>
    /// Fetches a preset-range AQI history series for a coordinate.
    /// </summary>
    /// <returns>AQI history points, ascending by time, trimmed to exactly the requested window.</returns>
    /// <exception cref="AirQualityException">On any request/response failure.</exception>
    public async Task<IReadOnlyList<HistoryPoint>> FetchHistoryAsync(
        double latitude, double longitude, HistoryRange range, CancellationToken cancellationToken = default)
    {
        var window = HistoryWindow(range);
        using var document = await FetchAsync(new Dictionary<string, string>
        {
            ["latitude"] = latitude.ToString(CultureInfo.InvariantCulture),
            ["longitude"] = longitude.ToString(CultureInfo.InvariantCulture),
            ["hourly"] = "us_aqi",
            ["past_days"] = window.PastDays.ToString(CultureInfo.InvariantCulture),
            ["forecast_days"] = "1", // ensures "today" is covered; trimmed to `now` below anyway
            ["timezone"] = "UTC",
        }, cancellationToken).ConfigureAwait(false);

        var root = document.RootElement;
        if (!root.TryGetProperty("hourly", out var hourly) || hourly.ValueKind != JsonValueKind.Object
            || !hourly.TryGetProperty("time", out var timesElement) || timesElement.ValueKind != JsonValueKind.Array
            || !hourly.TryGetProperty("us_aqi", out var valuesElement) || valuesElement.ValueKind != JsonValueKind.Array)
        {
            throw AirQualityException.MalformedResponse();
        }

        var now = DateTimeOffset.UtcNow;
        var start = now - window.Span;

        var points = new List<HistoryPoint>();
        foreach (var (timeString, rawValue) in Zip(timesElement, valuesElement))
        {
            if (rawValue.ValueKind != JsonValueKind.Number || !TryParseNaiveTime(timeString, out var date))
            {
                continue;
            }
            if (date < start || date > now)
            {
                continue;
            }
            points.Add(new HistoryPoint(date, rawValue.GetDouble()));
        }
        points.Sort((a, b) => a.Date.CompareTo(b.Date));
        return points;
    }

    /// <summary>Pairs two same-length JSON arrays element-by-element, mirroring <c>zip(times, values)</c>.</summary>
    private static IEnumerable<(string? Time, JsonElement Value)> Zip(JsonElement times, JsonElement values)
    {
        using var timeEnumerator = times.EnumerateArray().GetEnumerator();
        using var valueEnumerator = values.EnumerateArray().GetEnumerator();
        while (timeEnumerator.MoveNext() && valueEnumerator.MoveNext())
        {
            yield return (timeEnumerator.Current.ValueKind == JsonValueKind.String ? timeEnumerator.Current.GetString() : null, valueEnumerator.Current);
        }
    }

    /// <summary>Open-Meteo returns naive "YYYY-MM-DDTHH:mm" wall-clock strings in the requested timezone (we always request UTC) — no seconds, no offset — so append both before parsing.</summary>
    private static bool TryParseNaiveTime(string? text, out DateTimeOffset result)
    {
        result = default;
        return text != null && DateTimeOffset.TryParse(
            text + ":00Z", CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out result);
    }

    /// <summary>
    /// Builds and sends a GET request against the Open-Meteo air-quality API.
    /// </summary>
    /// <exception cref="OperationCanceledException">If the request was cancelled.</exception>
    /// <exception cref="AirQualityException"><see cref="AirQualityErrorKind.Network"/> for any other transport failure, <see cref="AirQualityErrorKind.Http"/> for a non-200 status.</exception>
    private async Task<JsonDocument> FetchAsync(IReadOnlyDictionary<string, string> query, CancellationToken cancellationToken)
    {
        var queryString = string.Join("&", query.Select(kv => $"{Uri.EscapeDataString(kv.Key)}={Uri.EscapeDataString(kv.Value)}"));
        using var request = new HttpRequestMessage(HttpMethod.Get, $"{Host}?{queryString}");
        request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));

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
            throw AirQualityException.Network(ex);
        }

        using var _ = response;
        if (!response.IsSuccessStatusCode)
        {
            throw AirQualityException.Http((int)response.StatusCode);
        }
        var data = await response.Content.ReadAsByteArrayAsync(cancellationToken).ConfigureAwait(false);
        return JsonDocument.Parse(data);
    }
}
