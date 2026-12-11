package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDownward
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.automirrored.filled.TrendingDown
import androidx.compose.material.icons.automirrored.filled.TrendingFlat
import androidx.compose.material.icons.automirrored.filled.TrendingUp
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.models.Severity
import org.davemercer.sensecapweather.models.TrendDirection

/** Corner radius of tiles and cards, dp (14 pt on iOS). */
val CardCorner = RoundedCornerShape(14.dp)

/** Minimum tile height, dp (TileMetrics.height). */
const val TILE_HEIGHT_DP = 200

/**
 * The rounded, outlined container every tile and station card sits in.
 * @param onClick makes it tappable when non-null.
 */
@Composable
fun CardSurface(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, content: @Composable ColumnScope.() -> Unit) {
    val border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)
    val color = MaterialTheme.colorScheme.surfaceContainer
    val inner: @Composable () -> Unit = { Column(Modifier.padding(16.dp), content = content) }
    if (onClick != null) Surface(onClick, modifier, shape = CardCorner, color = color, border = border, content = inner)
    else Surface(modifier, shape = CardCorner, color = color, border = border, content = inner)
}

/** A station card: a titled [CardSurface]. */
@Composable
fun StationCard(title: String, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    CardSurface(modifier.fillMaxWidth()) {
        Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        Column(Modifier.padding(top = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp), content = content)
    }
}

/** A coloured capsule label (UV risk, AQI tier). */
@Composable
fun SeverityBadge(text: String, severity: Severity) {
    Text(
        text,
        style = MaterialTheme.typography.labelSmall,
        fontWeight = FontWeight.SemiBold,
        color = severity.badgeTextColor,
        modifier = Modifier.background(severity.badgeColor, RoundedCornerShape(50)).padding(horizontal = 9.dp, vertical = 2.dp),
    )
}

/** "↓ low  ↑ high" — the 24-hour extremes line under a tile's value. */
@Composable
fun ExtremesLine(low: String, high: String) {
    val description = stringResource(R.string.a11y_24_hour_low_high, low, high)
    Row(
        Modifier.clearAndSetSemantics { contentDescription = description },
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        SmallIconText(Icons.Filled.ArrowDownward, low)
        SmallIconText(Icons.Filled.ArrowUpward, high)
    }
}

/** A tile's 3-hour trend line. */
@Composable
fun TrendLine(text: String, direction: TrendDirection) {
    val icon = when (direction) {
        TrendDirection.RISING -> Icons.AutoMirrored.Filled.TrendingUp
        TrendDirection.FALLING -> Icons.AutoMirrored.Filled.TrendingDown
        TrendDirection.STEADY -> Icons.AutoMirrored.Filled.TrendingFlat
    }
    val label = stringResource(
        when (direction) {
            TrendDirection.RISING -> R.string.trend_rising
            TrendDirection.FALLING -> R.string.trend_falling
            TrendDirection.STEADY -> R.string.trend_steady
        },
    )
    Row(Modifier.clearAndSetSemantics { contentDescription = "$label, $text" }) { SmallIconText(icon, text) }
}

/** A caption-sized icon and text. */
@Composable
fun SmallIconText(icon: androidx.compose.ui.graphics.vector.ImageVector, text: String) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        Icon(icon, null, Modifier.size(14.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** A secondary-coloured caption. */
@Composable
fun Caption(text: String, modifier: Modifier = Modifier) =
    Text(text, modifier, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
