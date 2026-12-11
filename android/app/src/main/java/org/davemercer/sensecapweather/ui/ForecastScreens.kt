package org.davemercer.sensecapweather.ui

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.formatting.UnitPreferences
import org.davemercer.sensecapweather.models.AQIForecast
import org.davemercer.sensecapweather.models.AQIRisk
import org.davemercer.sensecapweather.models.DailyForecastPeriod
import org.davemercer.sensecapweather.models.DevicePosition
import org.davemercer.sensecapweather.models.ForecastUnitConversion
import org.davemercer.sensecapweather.models.HourlyForecastPeriod
import org.davemercer.sensecapweather.networking.AirQualityClient
import org.davemercer.sensecapweather.networking.ForecastService
import org.davemercer.sensecapweather.networking.SenseCAPClient
import kotlin.coroutines.cancellation.CancellationException

/** What a forecast page has loaded. */
private data class ForecastData(
    val hourly: List<HourlyForecastPeriod> = emptyList(),
    val daily: List<DailyForecastPeriod> = emptyList(),
    val aqi: AQIForecast = AQIForecast.EMPTY,
)

/** Loads a 7-day forecast (NWS, falling back to Open-Meteo) plus the AQI forecast for [position]. */
private suspend fun loadForecast(position: DevicePosition): ForecastData = coroutineScope {
    val service = ForecastService()
    val hourly = async { service.fetchHourly(position.latitude, position.longitude, 24 * 7) }
    val daily = async { service.fetchDaily(position.latitude, position.longitude) }
    val h = hourly.await()
    val d = daily.await()
    val aqi = runCatching { AirQualityClient().fetchForecast(position.latitude, position.longitude) }.getOrDefault(AQIForecast.EMPTY)
    ForecastData(h, d, aqi)
}

/** Page 2: the station's forecast, at its SenseCAP-registered position (ForecastView.swift). */
@Composable
fun ForecastScreen() {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    var name by remember { mutableStateOf<String?>(null) }
    ForecastPage(
        title = stringResource(R.string.forecast),
        subtitle = name?.let { stringResource(R.string.forecast_at, it) },
    ) {
        val credentials = app.credentials.credentials.value ?: return@ForecastPage null // reset under us: nothing to show
        val info = SenseCAPClient(credentials).fetchDeviceInfo()
        name = info.name
        loadForecast(info.position)
    }
}

/**
 * Page 3: the forecast where the phone is (LocalForecastView.swift); asks for coarse location.
 * @param active whether this page is the one on screen — the pager composes neighbouring pages
 *   early, and the permission prompt must not appear until the user has actually swiped here.
 */
@Composable
fun LocalForecastScreen(active: Boolean) {
    val context = LocalContext.current
    // Saveable, so a rotation after the user answered (even "Don't allow") doesn't ask again.
    var permissionAnswered by rememberSaveable { mutableStateOf(LocationProvider.hasPermission(context)) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { permissionAnswered = true }
    LaunchedEffect(active) { if (active && !permissionAnswered) launcher.launch(Manifest.permission.ACCESS_COARSE_LOCATION) }
    if (!permissionAnswered) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        return
    }
    ForecastPage(title = stringResource(R.string.local_forecast), subtitle = null) {
        loadForecast(LocationProvider.current(context))
    }
}

/**
 * The shared page body: a pull-to-refresh 7-day grid of day cards; a card opens that day's hours.
 * @param load fetches the data, or returns null when there's nothing to fetch (credentials just
 *   cleared) and the page should be left as it is; its exceptions become the "Forecast unavailable" line.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ForecastPage(title: String, subtitle: String?, load: suspend () -> ForecastData?) {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    val units by app.settings.units.collectAsStateWithLifecycle()
    var data by remember { mutableStateOf(ForecastData()) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var selected by remember { mutableStateOf<DailyForecastPeriod?>(null) }
    var noHours by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val refresh: suspend () -> Unit = {
        loading = true
        try {
            load()?.let {
                data = it
                error = null
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: LocationProvider.LocationException) {
            error = e.message
        } catch (e: Exception) {
            error = errorMessage(context, e, Service.NWS)
        } finally {
            loading = false
        }
    }
    LaunchedEffect(Unit) { refresh() }
    fun hours(day: DailyForecastPeriod) = data.hourly.filter { Format.sameDay(it.time, day.date) }

    Scaffold(topBar = {
        TopAppBar(title = {
            Column {
                Text(title)
                subtitle?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            }
        })
    }) { padding ->
        PullToRefreshBox(loading, { scope.launch { refresh() } }, Modifier.padding(padding).fillMaxSize()) {
            LazyVerticalGrid(
                GridCells.Adaptive(112.dp),
                Modifier.fillMaxSize(),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                val err = error
                when {
                    err != null -> item(span = { GridItemSpan(maxLineSpan) }) {
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Icon(Icons.Filled.Warning, null, Modifier.size(18.dp), tint = MaterialTheme.colorScheme.error)
                            Text(stringResource(R.string.forecast_unavailable, err), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                    loading && data.daily.isEmpty() -> item(span = { GridItemSpan(maxLineSpan) }) {
                        Box(Modifier.fillMaxWidth().padding(top = 60.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                    }
                    else -> {
                        item(span = { GridItemSpan(maxLineSpan) }) {
                            Text(stringResource(R.string.seven_day_forecast), style = MaterialTheme.typography.titleMedium)
                        }
                        items(data.daily, key = { it.date.epochSecond }) { day ->
                            DayForecastCard(day, data.aqi.dailyAQI(day.date), units) {
                                if (hours(day).isEmpty()) noHours = true else selected = day
                            }
                        }
                    }
                }
            }
        }
    }
    selected?.let { day ->
        ModalBottomSheet(onDismissRequest = { selected = null }) {
            Text(Format.dayLabel(context, day.date, "EEEEMMMMd"), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(horizontal = 16.dp))
            LazyVerticalGrid(
                GridCells.Adaptive(72.dp),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(hours(day), key = { it.time.epochSecond }) { HourForecastCard(it, data.aqi.nearestHourlyAQI(it.time), units) }
            }
        }
    }
    if (noHours) {
        AlertDialog(
            onDismissRequest = { noHours = false },
            confirmButton = { TextButton({ noHours = false }) { Text(stringResource(android.R.string.ok)) } },
            title = { Text(stringResource(R.string.no_forecast_available)) },
        )
    }
}

/** The forecast's condition text, translated when it came from an Open-Meteo WMO code. */
@Composable
private fun conditionText(res: Int?, text: String) = res?.let { stringResource(it) } ?: text

/** "NW 10 kn" — direction and converted speed. */
@Composable
private fun windText(direction: String?, speed: String): String {
    val context = LocalContext.current
    return listOfNotNull(direction?.let { Format.compassPoint(context, it) }, speed).joinToString(" ")
}

/** One day of the 7-day grid (DayForecastCard). */
@Composable
private fun DayForecastCard(period: DailyForecastPeriod, aqi: Int?, units: UnitPreferences, onClick: () -> Unit) {
    val context = LocalContext.current
    Surface(onClick, shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceContainer,
        border = androidx.compose.foundation.BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
        Column(Modifier.padding(12.dp).heightIn(min = 166.dp).fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(Format.dayLabel(context, period.date), fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Icon(period.iconKey.vector, null, tint = MaterialTheme.colorScheme.primary)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                val high = ForecastUnitConversion.convertTemperature(period.high, period.unit, units.temperature)
                Text(high?.let { "$it${units.temperature.symbol}" } ?: "—", fontWeight = FontWeight.SemiBold)
                ForecastUnitConversion.convertTemperature(period.low, period.unit, units.temperature)?.let {
                    Text("$it°", color = MaterialTheme.colorScheme.outline)
                }
            }
            ForecastUnitConversion.convertWindText(period.windSpeed, units.speed)?.let { Caption(windText(period.windDirection, it)) }
            ForecastUnitConversion.convertWindText(period.windGust, units.speed)?.let { Caption(stringResource(R.string.gusts, it)) }
            aqi?.let { SeverityBadge(stringResource(R.string.aqi_value, it), AQIRisk.tier(it).severity) }
            Text(conditionText(period.shortForecastRes, period.shortForecast), style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.outline, textAlign = TextAlign.Center, maxLines = 2)
        }
    }
}

/** One hour of a day's sheet (HourForecastCard). */
@Composable
private fun HourForecastCard(period: HourlyForecastPeriod, aqi: Int?, units: UnitPreferences) {
    Surface(shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceContainer,
        border = androidx.compose.foundation.BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
        Column(Modifier.padding(vertical = 10.dp).heightIn(min = 120.dp).fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Caption(Format.time(period.time))
            Icon(period.iconKey.vector, null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.primary)
            val temp = ForecastUnitConversion.convertTemperature(period.temperature, period.unit, units.temperature)
            Text(temp?.let { "$it${units.temperature.symbol}" } ?: "—", fontWeight = FontWeight.SemiBold)
            period.pop?.takeIf { it > 0 }?.let { Text("$it%", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary) }
            ForecastUnitConversion.convertWindText(period.windSpeed, units.speed)?.let { Caption(windText(period.windDirection, it)) }
            ForecastUnitConversion.convertWindText(period.windGust, units.speed)?.let { Caption(stringResource(R.string.gust_abbreviated, it)) }
            aqi?.let {
                Text(stringResource(R.string.aqi_value, it), style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.SemiBold,
                    color = AQIRisk.tier(it).severity.badgeColor)
            }
        }
    }
}
