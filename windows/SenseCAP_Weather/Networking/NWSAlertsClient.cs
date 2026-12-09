using System.Globalization;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using SenseCAP_Weather.Models;

namespace SenseCAP_Weather.Networking;

/// <summary>
/// National Weather Service active alerts for a coordinate — mirrors
/// apache/cgi-bin/_nws_alerts.py's get_active_alerts() and
/// Networking/NWSAlertsClient.swift. Free, no API key, US-only. The
/// dashboard calls it with the station's SenseCAP position.
/// </summary>
public sealed class NWSAlertsClient
{
    /// <summary>Base URL for the National Weather Service API.</summary>
    private const string Host = "https://api.weather.gov";
    /// <summary>Identifies this app to NWS, which asks every client for a User-Agent; the same string <see cref="NWSClient"/> sends.</summary>
    private const string UserAgent = "SenseCAP_WeatherApp-Windows/1.0 (self-hosted personal weather dashboard)";
    /// <summary>The HttpClient requests go through — the shared one for real callers; tests inject one built on a stub handler.</summary>
    private readonly HttpClient _httpClient;

    /// <param name="httpClient">Client to perform requests on. Defaults to the shared instance.</param>
    public NWSAlertsClient(HttpClient? httpClient = null)
    {
        _httpClient = httpClient ?? SharedHttpClient.Instance;
    }

    /// <summary>The /alerts/active URL for a coordinate.</summary>
    /// <param name="latitude">Decimal degrees.</param>
    /// <param name="longitude">Decimal degrees.</param>
    /// <returns><c>.../alerts/active?point=&lt;lat&gt;,&lt;lon&gt;&amp;status=actual</c>, the point rounded to 4 decimal places (the most NWS accepts).</returns>
    public static string AlertsUrl(double latitude, double longitude)
    {
        static string Rounded(double value) => Math.Round(value, 4, MidpointRounding.AwayFromZero).ToString("0.####", CultureInfo.InvariantCulture);
        return $"{Host}/alerts/active?point={Rounded(latitude)},{Rounded(longitude)}&status=actual";
    }

    /// <summary>Fetches the alerts in force for a coordinate.</summary>
    /// <param name="latitude">Decimal degrees.</param>
    /// <param name="longitude">Decimal degrees.</param>
    /// <param name="cancellationToken">Cancels the request.</param>
    /// <param name="now">The current time for dropping ended alerts; defaults to now. Tests pass a fixed value.</param>
    /// <returns>The normalized alerts (see <see cref="NWSAlert.Normalize"/>), possibly empty. A point outside NWS coverage (NWS answers HTTP 400) also returns an empty list, since there's nothing NWS could warn about there.</returns>
    /// <exception cref="OperationCanceledException">If the request was cancelled.</exception>
    /// <exception cref="NWSException"><see cref="NWSErrorKind.Network"/> if NWS couldn't be reached, <see cref="NWSErrorKind.Http"/> for any other non-200 status.</exception>
    public async Task<IReadOnlyList<NWSAlert>> FetchActiveAsync(
        double latitude, double longitude, CancellationToken cancellationToken = default, DateTimeOffset? now = null)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, AlertsUrl(latitude, longitude));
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
        if (response.StatusCode == HttpStatusCode.BadRequest)
        {
            return [];
        }
        if (response.StatusCode != HttpStatusCode.OK)
        {
            throw NWSException.Http((int)response.StatusCode);
        }
        var body = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
        return NWSAlert.Normalize(body, now ?? DateTimeOffset.Now);
    }
}
