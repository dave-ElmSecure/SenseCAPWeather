package org.davemercer.sensecapweather.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.OpenInNew
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.WbCloudy
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import org.davemercer.sensecapweather.R

/** The SenseCAP Portal, where the API keys are created. */
const val PORTAL_URL = "https://sensecap.seeed.cc/portal/"

/** Opens [url] in the browser. */
fun openUrl(context: android.content.Context, url: String) {
    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}

/**
 * The first-run guide to finding the Device EUI and API keys — a port of SetupGuideView.swift.
 * @param buttonLabel "Continue" on first run, "Done" when reopened from onboarding.
 * @param onFinish called by the bottom button.
 */
@Composable
fun SetupGuideScreen(buttonLabel: String, onFinish: () -> Unit) {
    val context = LocalContext.current
    Surface(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Column(
                Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp).widthIn(max = 600.dp).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(22.dp),
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(Icons.Filled.WbCloudy, null, Modifier.size(44.dp), tint = MaterialTheme.colorScheme.primary)
                    Text(stringResource(R.string.welcome_to_sensecap_weather), style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                    Text(stringResource(R.string.welcome_body), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Text(stringResource(R.string.guide_intro))
                GuideStep(1, stringResource(R.string.guide_before_title), stringResource(R.string.guide_before_detail))
                GuideStep(2, stringResource(R.string.device_eui), stringResource(R.string.guide_eui_detail))
                GuideStep(3, stringResource(R.string.guide_keys_title), stringResource(R.string.guide_keys_detail))
                TextButton(onClick = { openUrl(context, PORTAL_URL) }) {
                    Icon(Icons.AutoMirrored.Filled.OpenInNew, null)
                    Text(stringResource(R.string.open_the_sensecap_portal), Modifier.padding(start = 8.dp))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(Icons.Filled.Lock, null, Modifier.size(16.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    Caption(stringResource(R.string.guide_privacy))
                }
            }
            Button(onClick = onFinish, modifier = Modifier.fillMaxWidth().padding(16.dp)) {
                Text(buttonLabel, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

/** One numbered step. */
@Composable
private fun GuideStep(number: Int, title: String, detail: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Surface(shape = CircleShape, color = MaterialTheme.colorScheme.primary, modifier = Modifier.size(28.dp)) {
            Box(contentAlignment = Alignment.Center) { Text("$number", color = MaterialTheme.colorScheme.onPrimary, fontWeight = FontWeight.Bold) }
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            Text(detail)
        }
    }
}
