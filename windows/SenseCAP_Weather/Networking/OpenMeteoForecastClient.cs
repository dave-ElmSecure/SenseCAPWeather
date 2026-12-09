using System.Net.Http;
using System.Globalization;
using System.Text.Json;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Networking;

/// <summary>Which failure mode an <see cref="OpenMeteoForecastException"/> represents.</summary>
public enum OpenMeteoForecastErrorKind
{
    Http,
    Network,
    MalformedResponse,
}

/// <summary>Thrown by <see cref="OpenMeteoForecastClient"/>'s methods on any request/response failure.</summary>
public sealed class OpenMeteoForecastException : Exception
{
    public OpenMeteoForecastErrorKind Kind { get; }
    public int? HttpStatusCode { get; }

    private OpenMeteoForecastException(OpenMeteoForecastErrorKind kind, string message, int? httpStatusCode = null, Exception? inner = null)
        : base(message, inner)
    {
        Kind = kind;
        HttpStatusCode = httpStatusCode;
    }

    public static OpenMeteoForecastException Http(int statusCode) =>
        new(OpenMeteoForecastErrorKind.Http, Loc.F("Open-Meteo returned HTTP {0}.", statusCode), statusCode);

    public static OpenMeteoForecastException Network(Exception inner) =>
        new(OpenMeteoForecastErrorKind.Network, Loc.F("Could not reach Open-Meteo: {0}", inner.Message), inner: inner);

    public static OpenMeteoForecastException MalformedResponse() =>
        new(OpenMeteoForecastErrorKind.MalformedResponse, Loc.T("Open-Meteo returned an unexpected response shape."));
}

/// <summary>
/// Global forecast fallback for <see cref="NWSClient"/>, which only covers
/// the US (see its own doc comment) — <see cref="ForecastService"/> falls
/// back to this whenever NWS can't serve a location. Open-Meteo's forecast
/// API (https://open-meteo.com/en/docs) is free, no API key, global
/// coverage — same source <see cref="AirQualityClient"/> already talks to,
/// just the weather-forecast endpoint instead of the air-quality one.
/// Builds the same <see cref="HourlyForecastPeriod"/>/<see cref="DailyForecastPeriod"/>
/// models NWSClient does (via <c>WeatherIconKeyExtensions.ForWMOCode</c> in
/// Models/Forecast.cs, translating Open-Meteo's numeric WMO weather codes
/// instead of NWS's free-text shortForecast), so ForecastView/
/// LocalForecastView and their card views don't need to know which source
/// produced them.
/// </summary>
public sealed class OpenMeteoForecastClient
{
    /// <summary>Open-Meteo forecast API base URL used by every request in this client.</summary>
    private const string Host = "https://api.open-meteo.com/v1/forecast";
    /// <summary>The HttpClient used to perform requests — real callers use the shared default; tests inject one built on a stub <see cref="HttpMessageHandler"/>.</summary>
    private readonly HttpClient _httpClient;

    /// <param name="httpClient">Client to perform requests on. Defaults to a shared instance.</param>
    public OpenMeteoForecastClient(HttpClient? httpClient = null)
    {
        _httpClient = httpClient ?? SharedHttpClient.Instance;
    }

    /// <summary>
    /// Fetches the next <paramref name="hours"/> hourly forecast periods for a coordinate.
    /// </summary>
    /// <exception cref="OpenMeteoForecastException">On any request/response failure.</exception>
    public async Task<IReadOnlyList<HourlyForecastPeriod>> FetchHourlyAsync(
        double latitude, double longitude, int hours = 24, CancellationToken cancellationToken = default)
    {
        using var document = await FetchAsync(new Dictionary<string, string>
        {
            ["latitude"] = latitude.ToString(CultureInfo.InvariantCulture),
            ["longitude"] = longitude.ToString(CultureInfo.InvariantCulture),
            ["hourly"] = "temperature_2m,precipitation_probability,weather_code,is_day,wind_speed_10m,wind_gusts_10m,wind_direction_10m",
            ["temperature_unit"] = "fahrenheit",
            ["wind_speed_unit"] = "mph",
            ["forecast_days"] = "7",
            ["timezone"] = "UTC",
        }, cancellationToken).ConfigureAwait(false);

        var root = document.RootElement;
        if (!root.TryGetProperty("hourly", out var hourly) || hourly.ValueKind != JsonValueKind.Object
            || !TryGetArray(hourly, "time", out var times)
            || !TryGetArray(hourly, "temperature_2m", out var temperatures)
            || !TryGetArray(hourly, "weather_code", out var codes)
            || !TryGetArray(hourly, "is_day", out var isDayFlags))
        {
            throw OpenMeteoForecastException.MalformedResponse();
        }
        TryGetArray(hourly, "precipitation_probability", out var pops);
        TryGetArray(hourly, "wind_speed_10m", out var windSpeeds);
        TryGetArray(hourly, "wind_gusts_10m", out var windGusts);
        TryGetArray(hourly, "wind_direction_10m", out var windDirections);

        var result = new List<HourlyForecastPeriod>();
        for (var index = 0; index < times.Count && result.Count < hours; index++)
        {
            if (!TryParseNaiveTime(GetString(times, index), out var time))
            {
                continue;
            }
            var code = GetInt(codes, index) ?? 0;
            var isDaytime = (GetInt(isDayFlags, index) ?? 1) == 1;
            var windSpeed = GetDouble(windSpeeds, index);
            var windGust = GetDouble(windGusts, index);

            result.Add(new HourlyForecastPeriod(
                time,
                GetInt(temperatures, index),
                "F",
                WeatherIconKeyExtensions.ForWMOCode(code, isDaytime),
                ShortForecast(code),
                GetInt(pops, index),
                WindText(windSpeed),
                GetDouble(windDirections, index) is { } direction ? MeasurementInfo.CompassLabel(direction) : null,
                GustText(windGust, windSpeed)));
        }
        return result;
    }

    /// <summary>
    /// Fetches the next <paramref name="days"/> calendar days of daily (high/low) forecast for a coordinate.
    /// </summary>
    /// <exception cref="OpenMeteoForecastException">On any request/response failure.</exception>
    public async Task<IReadOnlyList<DailyForecastPeriod>> FetchDailyAsync(
        double latitude, double longitude, int days = 7, CancellationToken cancellationToken = default)
    {
        using var document = await FetchAsync(new Dictionary<string, string>
        {
            ["latitude"] = latitude.ToString(CultureInfo.InvariantCulture),
            ["longitude"] = longitude.ToString(CultureInfo.InvariantCulture),
            ["daily"] = "weather_code,temperature_2m_max,temperature_2m_min,wind_speed_10m_max,wind_gusts_10m_max,wind_direction_10m_dominant",
            ["temperature_unit"] = "fahrenheit",
            ["wind_speed_unit"] = "mph",
            ["forecast_days"] = "7",
            ["timezone"] = "UTC",
        }, cancellationToken).ConfigureAwait(false);

        var root = document.RootElement;
        if (!root.TryGetProperty("daily", out var daily) || daily.ValueKind != JsonValueKind.Object
            || !TryGetArray(daily, "time", out var times)
            || !TryGetArray(daily, "temperature_2m_max", out var highs)
            || !TryGetArray(daily, "temperature_2m_min", out var lows)
            || !TryGetArray(daily, "weather_code", out var codes))
        {
            throw OpenMeteoForecastException.MalformedResponse();
        }
        TryGetArray(daily, "wind_speed_10m_max", out var windSpeeds);
        TryGetArray(daily, "wind_gusts_10m_max", out var windGusts);
        TryGetArray(daily, "wind_direction_10m_dominant", out var windDirections);

        var result = new List<DailyForecastPeriod>();
        for (var index = 0; index < times.Count && result.Count < days; index++)
        {
            // Daily "time" values are bare dates ("2026-08-18"), not
            // date-times — anchored to noon UTC so they land safely inside
            // the right calendar day regardless of the machine's own
            // timezone offset.
            if (!TryParseNaiveDate(GetString(times, index), out var date))
            {
                continue;
            }
            var code = GetInt(codes, index) ?? 0;
            var windSpeed = GetDouble(windSpeeds, index);
            var windGust = GetDouble(windGusts, index);

            result.Add(new DailyForecastPeriod(
                date,
                GetInt(highs, index),
                GetInt(lows, index),
                "F",
                WeatherIconKeyExtensions.ForWMOCode(code, true),
                ShortForecast(code),
                WindText(windSpeed),
                GetDouble(windDirections, index) is { } direction ? MeasurementInfo.CompassLabel(direction) : null,
                GustText(windGust, windSpeed)));
        }
        return result;
    }

    /// <summary>
    /// Open-Meteo returns naive "YYYY-MM-DDTHH:mm" wall-clock strings in the
    /// requested timezone (we always request UTC) — no seconds, no offset —
    /// so append both before parsing. Same approach as AirQualityClient's
    /// own naive-time parsing.
    /// </summary>
    private static bool TryParseNaiveTime(string? text, out DateTimeOffset result)
    {
        result = default;
        return text != null && DateTimeOffset.TryParse(
            text + ":00Z", CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out result);
    }

    /// <summary>Daily values are bare "YYYY-MM-DD" dates, one level coarser than the hourly timestamps above — anchor to noon UTC rather than midnight so the resulting date can't drift into the adjacent calendar day once interpreted in the machine's own timezone.</summary>
    private static bool TryParseNaiveDate(string? text, out DateTimeOffset result)
    {
        result = default;
        return text != null && DateTimeOffset.TryParse(
            text + "T12:00:00Z", CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out result);
    }

    /// <summary>Open-Meteo has no free-text equivalent of NWS's shortForecast — just numeric WMO weather codes — so this is the closest match to what a card's caption line shows on the NWS-backed path.</summary>
    /// <param name="code">The WMO weather interpretation code reported by Open-Meteo.</param>
    /// <returns>A short human-readable condition summary.</returns>
    private static string ShortForecast(int code) => code switch
    {
        0 => Loc.T("Clear"),
        1 => Loc.T("Mainly Clear"),
        2 => Loc.T("Partly Cloudy"),
        3 => Loc.T("Overcast"),
        45 or 48 => Loc.T("Fog"),
        51 or 53 or 55 => Loc.T("Drizzle"),
        56 or 57 => Loc.T("Freezing Drizzle"),
        61 or 63 or 65 => Loc.T("Rain"),
        66 or 67 => Loc.T("Freezing Rain"),
        71 or 73 or 75 => Loc.T("Snow"),
        77 => Loc.T("Snow Grains"),
        80 or 81 or 82 => Loc.T("Rain Showers"),
        85 or 86 => Loc.T("Snow Showers"),
        95 => Loc.T("Thunderstorm"),
        96 or 99 => Loc.T("Thunderstorm, Hail"),
        _ => Loc.T("Mixed"),
    };

    /// <summary>Formats a wind speed (already fetched in mph, via <c>wind_speed_unit=mph</c>) as free text matching NWSClient's own format (e.g. "10 mph"), so ForecastCards' rendering doesn't need to know which source produced a period.</summary>
    /// <param name="mph">Wind speed in miles per hour, or null if not reported.</param>
    /// <returns>"&lt;rounded&gt; mph", or null if <paramref name="mph"/> is null.</returns>
    private static string? WindText(double? mph) => mph is { } value
        ? $"{(int)Math.Round(value, MidpointRounding.AwayFromZero)} mph"
        : null;

    /// <summary>
    /// Formats a wind gust as free text, but only when it's notably higher
    /// than the sustained speed — Open-Meteo always reports a gust value,
    /// even a calm one equal to the sustained speed, unlike NWS's own
    /// windGust field (which is only present for a genuinely gusty period).
    /// A 10 mph margin approximates that same "notably gustier" threshold.
    /// </summary>
    /// <param name="mph">Gust speed in miles per hour, or null if not reported.</param>
    /// <param name="sustained">This period's sustained wind speed in miles per hour, for comparison.</param>
    /// <returns>"&lt;rounded&gt; mph", or null if either value is null or the gust isn't at least 10 mph above the sustained speed.</returns>
    private static string? GustText(double? mph, double? sustained) =>
        mph is { } gust && sustained is { } baseline && gust >= baseline + 10
            ? $"{(int)Math.Round(gust, MidpointRounding.AwayFromZero)} mph"
            : null;

    /// <summary>
    /// Builds and sends a GET request against the Open-Meteo forecast API.
    /// </summary>
    /// <exception cref="OperationCanceledException">If the request was cancelled.</exception>
    /// <exception cref="OpenMeteoForecastException"><see cref="OpenMeteoForecastErrorKind.Network"/> for any other transport failure, <see cref="OpenMeteoForecastErrorKind.Http"/> for a non-200 status.</exception>
    private async Task<JsonDocument> FetchAsync(IReadOnlyDictionary<string, string> query, CancellationToken cancellationToken)
    {
        var queryString = string.Join("&", query.Select(kv => $"{Uri.EscapeDataString(kv.Key)}={Uri.EscapeDataString(kv.Value)}"));
        using var request = new HttpRequestMessage(HttpMethod.Get, $"{Host}?{queryString}");
        request.Headers.Accept.Add(new System.Net.Http.Headers.MediaTypeWithQualityHeaderValue("application/json"));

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
            throw OpenMeteoForecastException.Network(ex);
        }

        using var _ = response;
        if (!response.IsSuccessStatusCode)
        {
            throw OpenMeteoForecastException.Http((int)response.StatusCode);
        }
        var data = await response.Content.ReadAsByteArrayAsync(cancellationToken).ConfigureAwait(false);
        return JsonDocument.Parse(data);
    }

    /// <summary>Defensive against Open-Meteo's parallel-array response ever coming back with mismatched lengths between fields — same spirit as the null-checking every field lookup here already does.</summary>
    private static bool TryGetArray(JsonElement parent, string property, out List<JsonElement> array)
    {
        if (parent.TryGetProperty(property, out var value) && value.ValueKind == JsonValueKind.Array)
        {
            array = [.. value.EnumerateArray()];
            return true;
        }
        array = [];
        return false;
    }

    private static string? GetString(List<JsonElement> array, int index) =>
        index < array.Count && array[index].ValueKind == JsonValueKind.String ? array[index].GetString() : null;

    private static int? GetInt(List<JsonElement> array, int index) =>
        index < array.Count && array[index].ValueKind == JsonValueKind.Number ? array[index].GetInt32() : null;

    private static double? GetDouble(List<JsonElement> array, int index) =>
        index < array.Count && array[index].ValueKind == JsonValueKind.Number ? array[index].GetDouble() : null;
}
