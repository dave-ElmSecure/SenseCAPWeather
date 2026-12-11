package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.models.NWSAlert

/** One alert's banner (NWSAlertBanner): severity bar, event, "Until …". */
@Composable
private fun AlertBanner(alert: NWSAlert, onClick: () -> Unit) {
    val color = alert.severity.color
    Surface(onClick, shape = CardCorner, color = MaterialTheme.colorScheme.surfaceContainer,
        border = androidx.compose.foundation.BorderStroke(1.dp, color.copy(alpha = 0.35f))) {
        Row(Modifier.padding(start = 6.dp, end = 12.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(Modifier.width(6.dp).height(36.dp).background(color, RoundedCornerShape(3.dp)))
            Icon(Icons.Filled.Warning, null, tint = color)
            Column(Modifier.weight(1f)) {
                Text(alert.event, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                alert.ends?.let { Caption(stringResource(R.string.alert_until, Format.alertTime(it))) }
            }
            Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = MaterialTheme.colorScheme.outline)
        }
    }
}

/**
 * The active NWS alerts above the tiles (NWSAlertsSection); a tap opens the full text.
 * @param error the last check's failure, shown as a quiet line under any alerts.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AlertsSection(alerts: List<NWSAlert>, error: String?) {
    if (alerts.isEmpty() && error == null) return
    var selected by remember { mutableStateOf<NWSAlert?>(null) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        alerts.forEach { alert -> AlertBanner(alert) { selected = alert } }
        error?.let {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Icon(Icons.Filled.CloudOff, null, Modifier.size(16.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                Caption(stringResource(R.string.alerts_check_failed, it))
            }
        }
    }
    selected?.let { alert ->
        ModalBottomSheet(onDismissRequest = { selected = null }) { AlertDetail(alert) }
    }
}

/** An alert's full text (NWSAlertDetailView). */
@Composable
private fun AlertDetail(alert: NWSAlert) {
    SelectionContainer {
        Column(Modifier.verticalScroll(rememberScrollState()).padding(16.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text(alert.event, style = MaterialTheme.typography.titleLarge)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Filled.Warning, null, tint = alert.severity.color)
                Text(stringResource(alert.severity.labelRes), style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.background(alert.severity.color.copy(alpha = 0.2f), RoundedCornerShape(50)).padding(horizontal = 8.dp, vertical = 3.dp))
            }
            if (alert.headline.isNotEmpty()) Text(alert.headline, style = MaterialTheme.typography.titleMedium)
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                alert.starts?.let { Caption(stringResource(R.string.alert_from, Format.alertTime(it))) }
                alert.ends?.let { Caption(stringResource(R.string.alert_until, Format.alertTime(it))) }
                if (alert.area.isNotEmpty()) Caption(stringResource(R.string.alert_area, alert.area))
            }
            Paragraphs(alert.description)
            if (alert.instruction.isNotEmpty()) {
                Text(stringResource(R.string.what_to_do), style = MaterialTheme.typography.titleMedium)
                Paragraphs(alert.instruction)
            }
            if (alert.sender.isNotEmpty()) Caption(stringResource(R.string.issued_by, alert.sender))
        }
    }
}

/** Text split on blank lines. */
@Composable
private fun Paragraphs(text: String) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) { text.split("\n\n").forEach { Text(it) } }
}
