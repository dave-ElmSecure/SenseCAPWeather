package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Sensors
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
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
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.launch
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.models.Credentials
import org.davemercer.sensecapweather.networking.SenseCAPClient
import kotlin.coroutines.cancellation.CancellationException

/**
 * Asks for the Device EUI, Application ID and API Key, checks them with one live SenseCAP request,
 * and saves them — a port of OnboardingView.swift. Shows the setup guide first on first run.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OnboardingScreen() {
    val context = LocalContext.current
    val app = context.applicationContext as SenseCAPApplication
    val seenGuide by app.settings.hasSeenSetupGuide.collectAsStateWithLifecycle()
    if (!seenGuide) {
        SetupGuideScreen(stringResource(R.string.continue_button)) { app.settings.setSeenSetupGuide() }
        return
    }
    var eui by rememberSaveable { mutableStateOf("") }
    var apiID by rememberSaveable { mutableStateOf("") }
    // The API key is a secret, so it stays in memory only (as on iOS), never in saved instance state.
    var apiKey by remember { mutableStateOf("") }
    // Not saveable: the check runs in this composition's scope, which a rotation cancels, so a
    // restored `true` would leave the button spinning with nothing running.
    var verifying by remember { mutableStateOf(false) }
    var error by rememberSaveable { mutableStateOf<String?>(null) }
    var showingGuide by rememberSaveable { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val canSubmit = eui.isNotBlank() && apiID.isNotBlank() && apiKey.isNotBlank()

    Scaffold(topBar = { TopAppBar(title = { Text(stringResource(R.string.app_name)) }) }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).imePadding().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Filled.Sensors, null, tint = MaterialTheme.colorScheme.primary)
                Text(stringResource(R.string.connect_your_station), style = MaterialTheme.typography.titleMedium)
            }
            Caption(stringResource(R.string.onboarding_where_found))
            TextButton(onClick = { showingGuide = true }) { Text(stringResource(R.string.how_do_i_find_these)) }
            OutlinedTextField(
                eui, { eui = it }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.device_eui)) }, singleLine = true,
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters, autoCorrectEnabled = false),
            )
            OutlinedTextField(
                apiID, { apiID = it }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.application_id)) }, singleLine = true,
                keyboardOptions = KeyboardOptions(autoCorrectEnabled = false),
            )
            OutlinedTextField(
                apiKey, { apiKey = it }, Modifier.fillMaxWidth(), label = { Text(stringResource(R.string.api_key)) }, singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
            )
            error?.let {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Icon(Icons.Filled.Warning, null, Modifier.size(18.dp), tint = MaterialTheme.colorScheme.error)
                    Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                }
            }
            Button(
                onClick = {
                    error = null
                    verifying = true
                    val trimmed = Credentials(eui.trim(), apiID.trim(), apiKey.trim())
                    scope.launch {
                        try {
                            SenseCAPClient(trimmed).fetchLatestReadings()
                            app.credentials.save(trimmed)
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            error = errorMessage(context, e)
                        } finally {
                            verifying = false
                        }
                    }
                },
                enabled = canSubmit && !verifying,
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (verifying) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                else Text(stringResource(R.string.get_started), fontWeight = FontWeight.SemiBold)
            }
        }
    }
    if (showingGuide) {
        ModalBottomSheet(onDismissRequest = { showingGuide = false }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
            SetupGuideScreen(stringResource(R.string.done)) { showingGuide = false }
        }
    }
}
