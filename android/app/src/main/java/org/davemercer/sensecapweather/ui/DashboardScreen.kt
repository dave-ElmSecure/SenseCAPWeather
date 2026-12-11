package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridScope
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.BatteryAlert
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material.icons.filled.HourglassBottom
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.models.FeelsLike
import org.davemercer.sensecapweather.models.StationHealth
import org.davemercer.sensecapweather.models.StationWarning
import org.davemercer.sensecapweather.models.TileOrder
import org.davemercer.sensecapweather.models.WindRose
import org.davemercer.sensecapweather.networking.SenseCAPClient
import java.time.Instant

/** Auto-refresh interval while the app is in the foreground, ms (5 minutes, SenseCAP's cadence). */
private const val AUTO_REFRESH_MS = 300_000L

/** Which tile's history sheet is open. */
private sealed class SelectedTile {
    data class ReadingTile(val measurementID: String) : SelectedTile()
    data object AirQuality : SelectedTile()
}

/**
 * Page 1: the dashboard (DashboardView.swift) — "As of", errors, station-health warnings, NWS alerts,
 * the tile grid in the saved order, then the station cards.
 * @param onOpenSettings opens Settings.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(viewModel: DashboardViewModel, onOpenSettings: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    val state by viewModel.state.collectAsStateWithLifecycle()
    val units by app.settings.units.collectAsStateWithLifecycle()
    val savedOrder by app.settings.tileOrder.collectAsStateWithLifecycle()
    val hidden by app.settings.hiddenTiles.collectAsStateWithLifecycle()
    val credentials by app.credentials.credentials.collectAsStateWithLifecycle()
    val client = remember(credentials) { credentials?.let { SenseCAPClient(it) } }
    var selected by remember { mutableStateOf<SelectedTile?>(null) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                viewModel.refresh().join()
                delay(AUTO_REFRESH_MS)
            }
        }
    }
    val now by produceState(Instant.now()) { while (true) { delay(60_000); value = Instant.now() } }
    val latest = state.readings.maxOfOrNull { it.time }
    val visibleIDs = dashboardTileIDs(state, savedOrder).filter { it !in hidden }
    val feelsLike = state.readings.firstOrNull { it.measurementID == "4097" }?.let { air ->
        FeelsLike.temperatureC(air.value, state.readings.firstOrNull { it.measurementID == "4098" }?.value,
            state.readings.firstOrNull { it.measurementID == "4105" }?.value)
    }

    Scaffold(topBar = {
        TopAppBar(
            title = {
                Column {
                    Text(stringResource(R.string.app_name))
                    state.deviceName?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                }
            },
            actions = {
                if (state.isLoading) CircularProgressIndicator(Modifier.padding(12.dp).size(24.dp), strokeWidth = 2.dp)
                else IconButton(onOpenSettings) { Icon(Icons.Filled.Settings, stringResource(R.string.settings)) }
            },
        )
    }) { padding ->
        PullToRefreshBox(state.isLoading, { viewModel.refresh() }, Modifier.padding(padding).fillMaxSize()) {
            LazyVerticalGrid(
                GridCells.Adaptive(150.dp),
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(16.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                fullWidth {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        latest?.let { Text(stringResource(R.string.as_of, Format.dateTimeMedium(it)), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                        state.error?.let {
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Icon(Icons.Filled.Warning, null, Modifier.size(18.dp), tint = MaterialTheme.colorScheme.error)
                                Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                            }
                        }
                        StationHealth.warnings(latest, state.status, now).forEach { warning ->
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Icon(
                                    when (warning) {
                                        is StationWarning.Stale -> Icons.Filled.HourglassBottom
                                        StationWarning.Offline -> Icons.Filled.CloudOff
                                        is StationWarning.BatteryLow -> Icons.Filled.BatteryAlert
                                    },
                                    null, Modifier.size(18.dp), tint = WarningOrange,
                                )
                                Text(Format.warning(context, warning, now), color = WarningOrange, style = MaterialTheme.typography.bodySmall)
                            }
                        }
                        AlertsSection(state.alerts, state.alertsError)
                        if (state.readings.isEmpty() && !state.isLoading && state.error == null) {
                            Caption(stringResource(R.string.no_readings_yet))
                        }
                    }
                }
                items(visibleIDs, key = { it }) { id ->
                    if (id == TileOrder.AIR_QUALITY_TILE_ID) {
                        state.airQuality?.let { AirQualityTile(it, state.airQualityExtremes) { selected = SelectedTile.AirQuality } }
                    } else {
                        state.readings.firstOrNull { it.measurementID == id }?.let { reading ->
                            ReadingTile(reading, state.extremes[id], state.trends[id], if (id == "4097") feelsLike else null, units) {
                                selected = SelectedTile.ReadingTile(id)
                            }
                        }
                    }
                }
                fullWidth { SunMoonCard(state.position) }
                fullWidth {
                    DerivedCard(state.readings.associate { it.measurementID to it.value }, state.extremes["4097"], state.position?.latitude, state.records)
                }
                fullWidth { RecordsCard(state.records) }
                fullWidth {
                    WindRoseCard(state.dailySeries?.let { WindRose.from(it[WindRose.DIRECTION_ID].orEmpty(), it[WindRose.SPEED_ID].orEmpty()) },
                        state.dailySeriesFailed, client)
                }
                state.position?.let { position -> fullWidth { RadarCard(position) } }
            }
        }
    }
    when (val tile = selected) {
        is SelectedTile.ReadingTile -> HistoryChartSheet(ChartSource.SenseCAP(tile.measurementID), Format.measurementLabel(context, tile.measurementID)) { selected = null }
        SelectedTile.AirQuality -> state.position?.let {
            HistoryChartSheet(ChartSource.AirQuality(it), stringResource(R.string.air_quality)) { selected = null }
        }
        null -> Unit
    }
}

/** Adds a full-width grid item. */
private fun LazyGridScope.fullWidth(content: @Composable () -> Unit) = item(span = { GridItemSpan(maxLineSpan) }) { content() }

/** Every tile the dashboard could show, in the saved order (hidden ones included). */
fun dashboardTileIDs(state: DashboardState, savedOrder: List<String>): List<String> {
    val ids = state.readings.map { it.measurementID } + listOfNotNull(TileOrder.AIR_QUALITY_TILE_ID.takeIf { state.airQuality != null && state.position != null })
    return TileOrder.ordered(ids, savedOrder)
}
