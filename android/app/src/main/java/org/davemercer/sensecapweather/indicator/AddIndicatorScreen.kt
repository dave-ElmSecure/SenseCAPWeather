package org.davemercer.sensecapweather.indicator

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.SettingsInputAntenna
import androidx.compose.material.icons.filled.WbSunny
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.launch
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.ui.Caption
import org.davemercer.sensecapweather.ui.SubPage
import kotlin.coroutines.cancellation.CancellationException

/**
 * Settings → Add SenseCAP Indicator (AddIndicatorView.swift): scan for Indicators in pairing mode,
 * pick one, enter the Wi-Fi network it should join, and pair.
 */
@Composable
fun AddIndicatorScreen(onBack: () -> Unit) {
    val context = LocalContext.current
    val client = remember { IndicatorProvisioningClient(context) }
    val discovered by client.discovered.collectAsStateWithLifecycle()
    val scanning by client.scanning.collectAsStateWithLifecycle()
    var selected by remember { mutableStateOf<DiscoveredIndicator?>(null) }
    var granted by remember {
        mutableStateOf(client.requiredPermissions.all { ContextCompat.checkSelfPermission(context, it) == android.content.pm.PackageManager.PERMISSION_GRANTED })
    }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        granted = result.values.all { it }
        if (granted) client.startScanning()
    }
    LaunchedEffect(Unit) { if (granted) client.startScanning() else launcher.launch(client.requiredPermissions) }
    DisposableEffect(Unit) { onDispose { client.stopScanning() } }

    val indicator = selected
    if (indicator != null) {
        WiFiStep(client, indicator, onBack = { selected = null }, onComplete = onBack)
        return
    }
    SubPage(stringResource(R.string.add_sensecap_indicator), onBack) { modifier ->
        Column(modifier) {
            when {
                !granted -> Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(stringResource(R.string.indicator_permission_needed))
                    Button({ launcher.launch(client.requiredPermissions) }) { Text(stringResource(R.string.allow)) }
                }
                discovered.isEmpty() -> Column(
                    Modifier.fillMaxWidth().padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Icon(Icons.Filled.SettingsInputAntenna, null, Modifier.size(44.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(stringResource(if (scanning) R.string.looking_for_indicators else R.string.no_indicators_found), style = MaterialTheme.typography.titleMedium)
                    Caption(stringResource(R.string.indicator_make_sure))
                    if (scanning) CircularProgressIndicator() else OutlinedButton({ client.startScanning() }) { Text(stringResource(R.string.rescan)) }
                }
                else -> LazyColumn {
                    items(discovered, key = { it.name }) { found ->
                        ListItem(
                            headlineContent = { Text(found.name) },
                            leadingContent = { Icon(Icons.Filled.WbSunny, null) },
                            modifier = Modifier.clickable { client.stopScanning(); selected = found },
                        )
                    }
                    item {
                        TextButton({ client.startScanning() }, Modifier.padding(8.dp), enabled = !scanning) { Text(stringResource(R.string.rescan)) }
                    }
                }
            }
        }
    }
}

/** The Wi-Fi step for one Indicator. */
@Composable
private fun WiFiStep(client: IndicatorProvisioningClient, indicator: DiscoveredIndicator, onBack: () -> Unit, onComplete: () -> Unit) {
    val app = LocalContext.current.applicationContext as SenseCAPApplication
    var ssid by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var pairing by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    SubPage(indicator.name, onBack) { modifier ->
        Column(modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            OutlinedTextField(ssid, { ssid = it }, Modifier.fillMaxWidth(), enabled = !pairing, singleLine = true,
                label = { Text(stringResource(R.string.wifi_network_name)) }, keyboardOptions = KeyboardOptions(autoCorrectEnabled = false))
            OutlinedTextField(password, { password = it }, Modifier.fillMaxWidth(), enabled = !pairing, singleLine = true,
                label = { Text(stringResource(R.string.wifi_password)) }, visualTransformation = PasswordVisualTransformation())
            Caption(stringResource(R.string.indicator_will_join, indicator.name))
            Button(
                onClick = {
                    val credentials = app.credentials.credentials.value ?: return@Button
                    pairing = true
                    scope.launch {
                        try {
                            client.provision(credentials, ssid, password, indicator)
                            onComplete()
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            error = e.localizedMessage
                        } finally {
                            pairing = false
                        }
                    }
                },
                enabled = ssid.isNotEmpty() && !pairing,
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (pairing) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp) else Text(stringResource(R.string.pair))
            }
        }
    }
    error?.let {
        AlertDialog(
            onDismissRequest = { error = null },
            title = { Text(stringResource(R.string.couldnt_pair)) },
            text = { Text(it) },
            confirmButton = { TextButton({ error = null }) { Text(stringResource(android.R.string.ok)) } },
        )
    }
}
