package org.davemercer.sensecapweather.networking

import org.davemercer.sensecapweather.models.DailyForecastPeriod
import org.davemercer.sensecapweather.models.HourlyForecastPeriod
import kotlin.coroutines.cancellation.CancellationException

/**
 * NWS first, Open-Meteo on any failure other than cancellation (outside the US, or an NWS outage)
 * — a port of ios/SenseCAP_Weather/Networking/ForecastService.swift.
 */
class ForecastService(
    private val nws: NWSClient = NWSClient(),
    private val openMeteo: OpenMeteoForecastClient = OpenMeteoForecastClient(),
) {
    /** Hourly periods for a position; see [NWSClient.fetchHourly]. */
    suspend fun fetchHourly(latitude: Double, longitude: Double, hours: Int = 24): List<HourlyForecastPeriod> = try {
        nws.fetchHourly(latitude, longitude, hours)
    } catch (e: CancellationException) {
        throw e
    } catch (_: Exception) {
        openMeteo.fetchHourly(latitude, longitude, hours)
    }

    /** Daily periods for a position; see [NWSClient.fetchDaily]. */
    suspend fun fetchDaily(latitude: Double, longitude: Double, days: Int = 7): List<DailyForecastPeriod> = try {
        nws.fetchDaily(latitude, longitude, days)
    } catch (e: CancellationException) {
        throw e
    } catch (_: Exception) {
        openMeteo.fetchDaily(latitude, longitude, days)
    }
}
