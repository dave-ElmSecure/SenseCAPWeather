package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Code
import androidx.compose.material.icons.filled.Contrast
import androidx.compose.material.icons.filled.GridView
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.ManageAccounts
import androidx.compose.material.icons.filled.SettingsInputAntenna
import androidx.compose.material.icons.filled.Straighten
import androidx.compose.material.icons.filled.WbCloudy
import androidx.compose.material.icons.automirrored.filled.Article
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import org.davemercer.sensecapweather.BuildConfig
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.formatting.PressureUnit
import org.davemercer.sensecapweather.formatting.SpeedUnit
import org.davemercer.sensecapweather.formatting.TemperatureUnit
import org.davemercer.sensecapweather.formatting.sortedByLabel
import org.davemercer.sensecapweather.indicator.AddIndicatorScreen
import org.davemercer.sensecapweather.models.AppTheme
import org.davemercer.sensecapweather.models.MeasurementInfo
import org.davemercer.sensecapweather.models.TileOrder
import org.davemercer.sensecapweather.widget.WidgetUpdater

/** The project's source code. */
const val REPOSITORY_URL = "https://github.com/dewmercer/SenseCAPWeather"

/** Shows the Settings page for [route]. */
@Composable
fun SettingsNavigation(route: Route, state: DashboardState, onNavigate: (Route) -> Unit) {
    val back = { onNavigate(route.parent ?: Route.HOME) }
    when (route) {
        Route.SETTINGS -> SettingsRoot(onNavigate, back)
        Route.APPEARANCE -> AppearanceScreen(back)
        Route.UNITS -> UnitsScreen(back)
        Route.TILE_ORDER -> TileOrderScreen(state, back)
        Route.ADD_INDICATOR -> AddIndicatorScreen(back)
        Route.ABOUT -> AboutScreen(back) { onNavigate(Route.LICENSES) }
        Route.LICENSES -> LicensesScreen(back)
        Route.HOME -> Unit
    }
}

/** A page with a back arrow. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SubPage(title: String, onBack: () -> Unit, content: @Composable (Modifier) -> Unit) {
    Scaffold(topBar = {
        TopAppBar(
            title = { Text(title) },
            navigationIcon = { IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, stringResource(R.string.back)) } },
        )
    }) { padding -> content(Modifier.padding(padding).fillMaxSize()) }
}

/** A navigation row. */
@Composable
private fun NavRow(icon: ImageVector, title: String, supporting: String? = null, onClick: () -> Unit) {
    ListItem(
        headlineContent = { Text(title) },
        supportingContent = supporting?.let { { Text(it) } },
        leadingContent = { Icon(icon, null) },
        modifier = Modifier.clickable(onClick = onClick),
    )
}

/** Settings (SettingsView.swift). */
@Composable
private fun SettingsRoot(onNavigate: (Route) -> Unit, onBack: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    var confirmReset by remember { mutableStateOf(false) }
    SubPage(stringResource(R.string.settings), onBack) { modifier ->
        Column(modifier.verticalScroll(rememberScrollState())) {
            NavRow(Icons.Filled.Contrast, stringResource(R.string.appearance)) { onNavigate(Route.APPEARANCE) }
            NavRow(Icons.Filled.Straighten, stringResource(R.string.units)) { onNavigate(Route.UNITS) }
            NavRow(Icons.Filled.GridView, stringResource(R.string.tile_order)) { onNavigate(Route.TILE_ORDER) }
            HorizontalDivider()
            NavRow(Icons.Filled.SettingsInputAntenna, stringResource(R.string.add_sensecap_indicator), stringResource(R.string.add_indicator_footer)) {
                onNavigate(Route.ADD_INDICATOR)
            }
            HorizontalDivider()
            ListItem(
                headlineContent = { Text(stringResource(R.string.change_device_credentials), color = MaterialTheme.colorScheme.error) },
                leadingContent = { Icon(Icons.Filled.ManageAccounts, null, tint = MaterialTheme.colorScheme.error) },
                modifier = Modifier.clickable { confirmReset = true },
            )
            HorizontalDivider()
            NavRow(Icons.Filled.Info, stringResource(R.string.about)) { onNavigate(Route.ABOUT) }
        }
    }
    if (confirmReset) {
        AlertDialog(
            onDismissRequest = { confirmReset = false },
            text = { Text(stringResource(R.string.reset_confirmation)) },
            confirmButton = {
                TextButton({
                    confirmReset = false
                    app.credentials.clear()
                    WidgetUpdater.onCredentialsCleared(app)
                }) { Text(stringResource(R.string.reset), color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton({ confirmReset = false }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}

/** A radio-button row. */
@Composable
private fun RadioRow(label: String, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().selectable(selected, onClick = onClick, role = Role.RadioButton).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        RadioButton(selected, null)
        Text(label, Modifier.padding(start = 12.dp))
    }
}

/** A section heading. */
@Composable
private fun SectionHeader(text: String) =
    Text(text, Modifier.padding(start = 16.dp, top = 16.dp, bottom = 4.dp), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)

/** Settings → Appearance. */
@Composable
private fun AppearanceScreen(onBack: () -> Unit) {
    val app = LocalContext.current.applicationContext as SenseCAPApplication
    val theme by app.settings.theme.collectAsStateWithLifecycle()
    SubPage(stringResource(R.string.appearance), onBack) { modifier ->
        Column(modifier) {
            listOf(AppTheme.SYSTEM to R.string.theme_system, AppTheme.LIGHT to R.string.theme_light, AppTheme.DARK to R.string.theme_dark).forEach { (t, label) ->
                RadioRow(stringResource(label), theme == t) { app.settings.setTheme(t) }
            }
        }
    }
}

/** Settings → Units: each picker sorted by its translated label, as on iOS. */
@Composable
private fun UnitsScreen(onBack: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    val units by app.settings.units.collectAsStateWithLifecycle()
    SubPage(stringResource(R.string.units), onBack) { modifier ->
        Column(modifier.verticalScroll(rememberScrollState())) {
            SectionHeader(stringResource(R.string.temperature_section))
            sortedByLabel(TemperatureUnit.entries) { context.getString(it.labelRes) }.forEach {
                RadioRow(stringResource(it.labelRes), units.temperature == it) { app.settings.setTemperatureUnit(it) }
            }
            SectionHeader(stringResource(R.string.pressure_section))
            sortedByLabel(PressureUnit.entries) { context.getString(it.labelRes) }.forEach {
                RadioRow(stringResource(it.labelRes), units.pressure == it) { app.settings.setPressureUnit(it) }
            }
            SectionHeader(stringResource(R.string.wind_speed_section))
            sortedByLabel(SpeedUnit.entries) { context.getString(it.labelRes) }.forEach {
                RadioRow(stringResource(it.labelRes), units.speed == it) { app.settings.setSpeedUnit(it) }
            }
        }
    }
}

/**
 * Settings → Tile Order: move tiles up/down and switch them on/off. (iOS drags rows in edit mode;
 * here the arrow buttons do the same moves and work with TalkBack.)
 */
@Composable
private fun TileOrderScreen(state: DashboardState, onBack: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    val saved by app.settings.tileOrder.collectAsStateWithLifecycle()
    val hidden by app.settings.hiddenTiles.collectAsStateWithLifecycle()
    val items = dashboardTileIDs(state, saved)
    fun move(from: Int, to: Int) {
        val list = items.toMutableList()
        list.add(to, list.removeAt(from))
        app.settings.setTileOrder(TileOrder.saving(list, saved))
    }
    SubPage(stringResource(R.string.tile_order), onBack) { modifier ->
        if (items.isEmpty()) {
            Text(stringResource(R.string.tile_order_empty), modifier.padding(16.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
            return@SubPage
        }
        LazyColumn(modifier) {
            itemsIndexed(items, key = { _, id -> id }) { index, id ->
                val label = if (id == TileOrder.AIR_QUALITY_TILE_ID) stringResource(R.string.air_quality) else Format.measurementLabel(context, id)
                ListItem(
                    headlineContent = { Text(label) },
                    leadingContent = {
                        Icon(if (id == TileOrder.AIR_QUALITY_TILE_ID) Icons.Filled.WbCloudy else MeasurementInfo.info(id).icon.vector, null)
                    },
                    trailingContent = {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            IconButton({ move(index, index - 1) }, enabled = index > 0) {
                                Icon(Icons.Filled.KeyboardArrowUp, stringResource(R.string.move_up, label))
                            }
                            IconButton({ move(index, index + 1) }, enabled = index < items.size - 1) {
                                Icon(Icons.Filled.KeyboardArrowDown, stringResource(R.string.move_down, label))
                            }
                            Switch(id !in hidden, { shown -> app.settings.setHiddenTiles(TileOrder.settingHidden(id, !shown, hidden)) })
                        }
                    },
                )
            }
            item { Caption(stringResource(R.string.tile_order_footer), Modifier.padding(16.dp)) }
            item {
                TextButton({ app.settings.resetTiles() }, Modifier.padding(horizontal = 8.dp), enabled = saved.isNotEmpty() || hidden.isNotEmpty()) {
                    Text(stringResource(R.string.reset_to_default))
                }
                Caption(stringResource(R.string.reset_to_default_footer), Modifier.padding(horizontal = 16.dp))
            }
        }
    }
}

/** Settings → About (AboutView.swift), plus the Android-only third-party licences link. */
@Composable
private fun AboutScreen(onBack: () -> Unit, onLicenses: () -> Unit) {
    val context = LocalContext.current
    SubPage(stringResource(R.string.about), onBack) { modifier ->
        Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Filled.WbCloudy, null, Modifier.size(48.dp), tint = MaterialTheme.colorScheme.primary)
                Text(stringResource(R.string.app_name), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                SelectionContainer {
                    Caption(stringResource(R.string.version_build, BuildConfig.VERSION_NAME, BuildConfig.VERSION_CODE.toString()))
                }
            }
            Text(stringResource(R.string.open_source), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.open_source_body))
            NavRow(Icons.Filled.Code, stringResource(R.string.view_source_on_github)) { openUrl(context, REPOSITORY_URL) }
            Text(stringResource(R.string.third_party_software), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.third_party_body))
            NavRow(Icons.AutoMirrored.Filled.Article, stringResource(R.string.third_party_licences)) { onLicenses() }
        }
    }
}

/** About → Third-party licences: every component, its copyright and licence, with the licence text. */
@Composable
private fun LicensesScreen(onBack: () -> Unit) {
    val context = LocalContext.current
    var shown by remember { mutableStateOf<String?>(null) }
    SubPage(stringResource(R.string.third_party_licences), onBack) { modifier ->
        LazyColumn(modifier) {
            itemsIndexed(THIRD_PARTY) { _, c ->
                ListItem(
                    headlineContent = { Text(c.name) },
                    supportingContent = { Text("${c.copyright}\n${c.license}") },
                    modifier = Modifier.clickable {
                        if (c.licenseAsset != null) shown = c.licenseAsset else openUrl(context, c.url)
                    },
                )
                HorizontalDivider()
            }
        }
    }
    shown?.let { asset ->
        val text = remember(asset) { runCatching { context.assets.open("licenses/$asset").bufferedReader().readText() }.getOrDefault("") }
        AlertDialog(
            onDismissRequest = { shown = null },
            confirmButton = { TextButton({ shown = null }) { Text(stringResource(R.string.done)) } },
            text = {
                Text(text, Modifier.verticalScroll(rememberScrollState()), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall)
            },
        )
    }
}
