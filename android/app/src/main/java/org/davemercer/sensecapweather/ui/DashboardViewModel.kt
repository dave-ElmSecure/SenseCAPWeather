package org.davemercer.sensecapweather.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.models.AirQualityReading
import org.davemercer.sensecapweather.models.DevicePosition
import org.davemercer.sensecapweather.models.HistoryPoint
import org.davemercer.sensecapweather.models.HistoryRange
import org.davemercer.sensecapweather.models.NWSAlert
import org.davemercer.sensecapweather.models.Reading
import org.davemercer.sensecapweather.models.RecordsStore
import org.davemercer.sensecapweather.models.SeriesSource
import org.davemercer.sensecapweather.models.StationRecords
import org.davemercer.sensecapweather.models.StationStatus
import org.davemercer.sensecapweather.models.ValueRange
import org.davemercer.sensecapweather.models.ValueTrend
import org.davemercer.sensecapweather.networking.AirQualityClient
import org.davemercer.sensecapweather.networking.NWSAlertsClient
import org.davemercer.sensecapweather.networking.SenseCAPClient
import org.davemercer.sensecapweather.widget.WidgetUpdater
import java.io.File
import kotlin.coroutines.cancellation.CancellationException

/**
 * Everything the dashboard shows.
 * @property dailySeries today's readings by measurement (null until first loaded).
 * @property dailySeriesFailed the first daily-summary fetch failed (Wind Rose shows the failure).
 * @property position the station's SenseCAP position, set only once Air Quality has loaded for it
 *   (exactly as on iOS: AQ tile and Radar card come and go together).
 * @property error the readings request's failure text — the app-level error line.
 */
data class DashboardState(
    val readings: List<Reading> = emptyList(),
    val extremes: Map<String, ValueRange> = emptyMap(),
    val trends: Map<String, ValueTrend> = emptyMap(),
    val dailySeries: Map<String, List<HistoryPoint>>? = null,
    val dailySeriesFailed: Boolean = false,
    val records: StationRecords? = null,
    val status: StationStatus? = null,
    val airQuality: AirQualityReading? = null,
    val airQualityExtremes: ValueRange? = null,
    val position: DevicePosition? = null,
    val deviceName: String? = null,
    val alerts: List<NWSAlert> = emptyList(),
    val alertsError: String? = null,
    val isLoading: Boolean = false,
    val error: String? = null,
) {
    /**
     * The state once the station's device info (and so its position) can't be had: no Air Quality,
     * radar, Sun & Moon, alerts or station name — never a previous station's.
     * @return a copy with every position-dependent value cleared; readings, records and status kept.
     */
    fun withoutPosition(): DashboardState =
        copy(airQuality = null, airQualityExtremes = null, position = null, deviceName = null, alerts = emptyList(), alertsError = null)
}

/**
 * Loads the dashboard — a port of DashboardView.swift's refresh functions. Each refresh runs the
 * readings, daily summary (+ Records backfill), station status and position-dependent fetches in
 * parallel; a newer refresh cancels an older one still running.
 */
class DashboardViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as SenseCAPApplication
    private val _state = MutableStateFlow(DashboardState())

    /** The dashboard's state. */
    val state: StateFlow<DashboardState> = _state

    /** The refresh in progress, if any. */
    private var refreshJob: Job? = null

    init {
        // New or cleared credentials mean a different station (or none): drop everything shown for
        // the old one, and stop a refresh still fetching with the old credentials.
        viewModelScope.launch {
            app.credentials.credentials.drop(1).distinctUntilChanged().collect {
                refreshJob?.cancel()
                _state.value = DashboardState()
            }
        }
    }

    /** A client for the saved credentials, or null after a reset. */
    private fun client(): SenseCAPClient? = app.credentials.credentials.value?.let { SenseCAPClient(it) }

    /** Starts a refresh, superseding any in progress. */
    fun refresh(): Job {
        refreshJob?.cancel()
        return viewModelScope.launch {
            val client = client() ?: return@launch
            listOf(
                launch { refreshReadings(client) },
                launch { refreshDaily(client) },
                launch { refreshStatus(client) },
                launch { refreshPositionDependents(client) },
            ).joinAll()
            if (app.credentials.credentials.value != null) {
                val s = _state.value
                // Only this refresh's readings: after a failed fetch the tiles are older ones.
                WidgetUpdater.onDashboardRefreshed(app, if (s.error == null) s.readings else emptyList(), app.settings.units.value, s.position)
            }
        }.also { refreshJob = it }
    }

    /**
     * Latest readings (rain as its rolling 24 h total); on failure keeps the old tiles and sets [DashboardState.error].
     * @param client the client for the saved credentials.
     */
    private suspend fun refreshReadings(client: SenseCAPClient) {
        _state.update { it.copy(isLoading = true) }
        try {
            val readings = client.fetchLatestReadings()
            _state.update { it.copy(readings = readings, error = null) }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            _state.update { it.copy(error = errorMessage(app, e)) }
        } finally {
            _state.update { it.copy(isLoading = false) }
        }
    }

    /**
     * Today's series (highs/lows, trends, Wind Rose, Derived) then the Records backfill and update.
     * @param client the client for the saved credentials.
     */
    private suspend fun refreshDaily(client: SenseCAPClient) {
        try {
            val summary = client.fetchDailySummary()
            _state.update { it.copy(extremes = summary.extremes, trends = summary.trends, dailySeries = summary.series, dailySeriesFailed = false) }
            val eui = app.credentials.credentials.value?.deviceEUI ?: return
            val store = RecordsStore.forDevice(eui, File(app.filesDir, "records"))
            val records = store.refresh(SeriesSource { s, e -> client.fetchSeries(s, e) }, summary.series)
            _state.update { it.copy(records = records) }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            _state.update { if (it.dailySeries == null) it.copy(dailySeriesFailed = true) else it }
        }
    }

    /**
     * The station's online/battery status for the warning banner; a failure keeps the last one.
     * @param client the client for the saved credentials.
     */
    private suspend fun refreshStatus(client: SenseCAPClient) {
        try {
            val status = client.fetchStationStatus()
            _state.update { it.copy(status = status) }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Keep the last status; the banner is advisory.
        }
    }

    /**
     * Device info (name, position), then alerts and Air Quality for that position in parallel.
     * @param client the client for the saved credentials.
     */
    private suspend fun refreshPositionDependents(client: SenseCAPClient) {
        val info = try {
            client.fetchDeviceInfo()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            _state.update { it.withoutPosition() }
            return
        }
        _state.update { it.copy(deviceName = info.name) }
        kotlinx.coroutines.coroutineScope {
            launch { refreshAlerts(info.position) }
            launch { refreshAirQuality(info.position) }
        }
    }

    /**
     * Active NWS alerts at the station; a failure sets [DashboardState.alertsError].
     * @param position the station's SenseCAP position.
     */
    private suspend fun refreshAlerts(position: DevicePosition) {
        try {
            val alerts = NWSAlertsClient().fetchActive(position.latitude, position.longitude)
            _state.update { it.copy(alerts = alerts, alertsError = null) }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            _state.update { it.copy(alertsError = errorMessage(app, e, Service.NWS)) }
        }
    }

    /**
     * Current AQI and its 24 h range; success also publishes [position] (so Radar and Sun & Moon
     * appear with the AQ tile, as on iOS), failure clears all three.
     * @param position the station's SenseCAP position.
     */
    private suspend fun refreshAirQuality(position: DevicePosition) {
        val client = AirQualityClient()
        try {
            val reading = client.fetchCurrent(position.latitude, position.longitude)
            _state.update { it.copy(position = position, airQuality = reading) }
            val history = try {
                client.fetchHistory(position.latitude, position.longitude, HistoryRange.DAY)
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                null
            }
            _state.update { it.copy(airQualityExtremes = history?.let { h -> ValueRange.of(h.map { p -> p.value }) }) }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            _state.update { it.copy(airQuality = null, airQualityExtremes = null, position = null) }
        }
    }
}
