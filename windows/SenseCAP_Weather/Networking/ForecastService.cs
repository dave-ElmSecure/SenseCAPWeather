using System.Net.Http;
using SenseCAP_Weather.Models;

namespace SenseCAP_Weather.Networking;

/// <summary>
/// Wraps <see cref="NWSClient"/> and <see cref="OpenMeteoForecastClient"/>
/// behind the same <c>FetchHourlyAsync(latitude, longitude, hours)</c>/
/// <c>FetchDailyAsync(latitude, longitude, days)</c> signatures NWSClient
/// exposes on its own — Views/ForecastView.xaml.cs and
/// Views/LocalForecastView.xaml.cs hold one of these instead of an
/// NWSClient directly, with no other code changes needed.
///
/// NWS (api.weather.gov) is US-only (see NWSClient's doc comment), so a
/// device or station outside the US would otherwise see every forecast
/// fetch fail. This tries NWS first — it's the source this app has always
/// used, and its data comes from the same office that issues US warnings —
/// and falls back to Open-Meteo's global forecast API for any failure other
/// than cancellation: an out-of-coverage location, but just as usefully a
/// transient NWS outage, since Open-Meteo is a fully independent service.
/// A cancelled request propagates untouched so a superseded request (e.g. a
/// refresh racing the initial load) doesn't trigger a pointless retry
/// against the fallback too.
/// </summary>
public sealed class ForecastService
{
    /// <summary>Primary (US-only) forecast source, tried first.</summary>
    private readonly NWSClient _nwsClient;
    /// <summary>Global fallback forecast source, used when <see cref="_nwsClient"/> fails for any reason other than cancellation.</summary>
    private readonly OpenMeteoForecastClient _openMeteoClient;

    /// <summary>
    /// <paramref name="httpClient"/> defaults to a shared instance for every
    /// real caller (passed through to both wrapped clients); tests inject
    /// one backed by a stub <see cref="HttpMessageHandler"/> so the
    /// NWS-then-Open-Meteo fallback logic above can be exercised offline.
    /// </summary>
    /// <param name="httpClient">Client both wrapped clients perform requests on. Defaults to a shared instance.</param>
    public ForecastService(HttpClient? httpClient = null)
    {
        _nwsClient = new NWSClient(httpClient);
        _openMeteoClient = new OpenMeteoForecastClient(httpClient);
    }

    /// <summary>
    /// Fetches the hourly forecast for a coordinate, trying NWS first and
    /// falling back to Open-Meteo on any non-cancellation failure.
    /// </summary>
    /// <returns>Hourly forecast periods from whichever source succeeded.</returns>
    /// <exception cref="OperationCanceledException">If the NWS request was cancelled.</exception>
    public async Task<IReadOnlyList<HourlyForecastPeriod>> FetchHourlyAsync(
        double latitude, double longitude, int hours = 24, CancellationToken cancellationToken = default)
    {
        try
        {
            return await _nwsClient.FetchHourlyAsync(latitude, longitude, hours, cancellationToken).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch
        {
            return await _openMeteoClient.FetchHourlyAsync(latitude, longitude, hours, cancellationToken).ConfigureAwait(false);
        }
    }

    /// <summary>
    /// Fetches the daily forecast for a coordinate, trying NWS first and
    /// falling back to Open-Meteo on any non-cancellation failure.
    /// </summary>
    /// <returns>Daily forecast periods from whichever source succeeded.</returns>
    /// <exception cref="OperationCanceledException">If the NWS request was cancelled.</exception>
    public async Task<IReadOnlyList<DailyForecastPeriod>> FetchDailyAsync(
        double latitude, double longitude, int days = 7, CancellationToken cancellationToken = default)
    {
        try
        {
            return await _nwsClient.FetchDailyAsync(latitude, longitude, days, cancellationToken).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch
        {
            return await _openMeteoClient.FetchDailyAsync(latitude, longitude, days, cancellationToken).ConfigureAwait(false);
        }
    }
}
