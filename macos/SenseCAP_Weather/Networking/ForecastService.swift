import Foundation

/// Wraps NWSClient and OpenMeteoForecastClient behind the same
/// fetchHourly(latitude:longitude:hours:)/fetchDaily(latitude:longitude:days:)
/// signatures NWSClient exposes on its own — ForecastView and
/// LocalForecastView hold one of these instead of an NWSClient directly, with
/// no other code changes needed.
///
/// NWS (api.weather.gov) is US-only (see NWSClient's doc comment), so a
/// device or station outside the US would otherwise see every forecast
/// fetch fail. This tries NWS first — it's the source this app has always
/// used, and its data comes from the same office that issues US warnings —
/// and falls back to Open-Meteo's global forecast API for any failure other
/// than cancellation: an out-of-coverage location, but just as usefully a
/// transient NWS outage, since Open-Meteo is a fully independent service.
/// CancellationError propagates untouched so a superseded request (e.g.
/// pull-to-refresh racing the initial load) doesn't trigger a pointless
/// retry against the fallback too.
actor ForecastService {
    /// Primary (US-only) forecast source, tried first.
    private let nwsClient: NWSClient
    /// Global fallback forecast source, used when `nwsClient` fails for any
    /// reason other than cancellation.
    private let openMeteoClient: OpenMeteoForecastClient

    /// `urlSession` defaults to `.shared` for every real caller (passed
    /// through to both wrapped clients); tests inject a session backed by a
    /// stub `URLProtocol` so the NWS-then-Open-Meteo fallback logic above
    /// can be exercised offline.
    ///
    /// - Parameter urlSession: Session both wrapped clients perform
    ///   requests on. Defaults to `.shared`.
    init(urlSession: URLSession = .shared) {
        nwsClient = NWSClient(urlSession: urlSession)
        openMeteoClient = OpenMeteoForecastClient(urlSession: urlSession)
    }

    /// Fetches the hourly forecast for a coordinate, trying NWS first and
    /// falling back to Open-Meteo on any non-cancellation failure.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    ///   - hours: How many upcoming hourly periods to return. Defaults to 24.
    /// - Returns: Hourly forecast periods from whichever source succeeded.
    /// - Throws: `CancellationError` if the NWS request was cancelled;
    ///   otherwise whatever error the Open-Meteo fallback raises if it also fails.
    func fetchHourly(latitude: Double, longitude: Double, hours: Int = 24) async throws -> [HourlyForecastPeriod] {
        do {
            return try await nwsClient.fetchHourly(latitude: latitude, longitude: longitude, hours: hours)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            return try await openMeteoClient.fetchHourly(latitude: latitude, longitude: longitude, hours: hours)
        }
    }

    /// Fetches the daily forecast for a coordinate, trying NWS first and
    /// falling back to Open-Meteo on any non-cancellation failure.
    ///
    /// - Parameters:
    ///   - latitude: Location latitude, decimal degrees.
    ///   - longitude: Location longitude, decimal degrees.
    ///   - days: How many upcoming calendar days to return. Defaults to 7.
    /// - Returns: Daily forecast periods from whichever source succeeded.
    /// - Throws: `CancellationError` if the NWS request was cancelled;
    ///   otherwise whatever error the Open-Meteo fallback raises if it also fails.
    func fetchDaily(latitude: Double, longitude: Double, days: Int = 7) async throws -> [DailyForecastPeriod] {
        do {
            return try await nwsClient.fetchDaily(latitude: latitude, longitude: longitude, days: days)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            return try await openMeteoClient.fetchDaily(latitude: latitude, longitude: longitude, days: days)
        }
    }
}
