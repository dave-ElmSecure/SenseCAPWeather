package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Masks
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.formatting.ReadingFormatter
import org.davemercer.sensecapweather.formatting.UnitPreferences
import org.davemercer.sensecapweather.formatting.roundHalfAwayFromZero
import org.davemercer.sensecapweather.models.AQIRisk
import org.davemercer.sensecapweather.models.AirQualityReading
import org.davemercer.sensecapweather.models.MeasurementInfo
import org.davemercer.sensecapweather.models.Reading
import org.davemercer.sensecapweather.models.Trend
import org.davemercer.sensecapweather.models.ValueRange
import org.davemercer.sensecapweather.models.ValueTrend
import java.util.Locale

/** The tinted rounded square behind a tile's icon. */
@Composable
private fun TileIcon(icon: ImageVector, rotation: Float = 0f) {
    Box(
        Modifier.size(40.dp).background(MaterialTheme.colorScheme.primary.copy(alpha = 0.14f), RoundedCornerShape(10.dp)),
        contentAlignment = Alignment.Center,
    ) { Icon(icon, null, Modifier.rotate(rotation), tint = MaterialTheme.colorScheme.primary) }
}

/**
 * One measurement tile (TileView.swift): icon, label, value in the chosen units, 24-hour low/high,
 * 3-hour trend, and "Feels like" on Temperature; compass point on Wind Direction, risk badge on UV.
 */
@Composable
fun ReadingTile(
    reading: Reading,
    extremes: ValueRange?,
    trend: ValueTrend?,
    feelsLikeC: Double?,
    units: UnitPreferences,
    onClick: () -> Unit,
) {
    val context = LocalContext.current
    val id = reading.measurementID
    val info = MeasurementInfo.info(id)
    fun format(value: Double) = ReadingFormatter.displayString(id, value, reading.unit, units)
    CardSurface(Modifier.fillMaxWidth().heightIn(min = TILE_HEIGHT_DP.dp), onClick) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            TileIcon(info.icon.vector, if (id == "4104") reading.value.toFloat() else 0f)
            Text(Format.measurementLabel(context, id), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(format(reading.value), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                extremes?.let { ExtremesLine(format(it.min), format(it.max)) }
                trend?.let { TrendLine(Trend.changeString(it, id, reading.unit, units), Trend.direction(it, id)) }
                feelsLikeC?.let { Caption(stringResource(R.string.feels_like, ReadingFormatter.displayString("4097", it, "°C", units))) }
            }
            when (id) {
                "4104" -> Text(Format.compass(context, reading.value), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.outline)
                "4190" -> MeasurementInfo.uvRisk(reading.value).let { SeverityBadge(stringResource(it.labelRes), it.severity) }
            }
            Spacer(Modifier.size(0.dp))
        }
    }
}

/** The Air Quality tile (AirQualityTileView.swift): US AQI, its tier badge, and PM2.5. */
@Composable
fun AirQualityTile(reading: AirQualityReading, extremes: ValueRange?, onClick: () -> Unit) {
    val risk = AQIRisk.tier(reading.aqi)
    CardSurface(Modifier.fillMaxWidth().heightIn(min = TILE_HEIGHT_DP.dp), onClick) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            TileIcon(Icons.Filled.Masks)
            Text(stringResource(R.string.air_quality), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text("${reading.aqi}", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
            extremes?.let { ExtremesLine("${roundHalfAwayFromZero(it.min).toInt()}", "${roundHalfAwayFromZero(it.max).toInt()}") }
            SeverityBadge(stringResource(risk.labelRes), risk.severity)
            reading.pm2_5?.let {
                Text(stringResource(R.string.pm25_value, String.format(Locale.getDefault(), "%.1f", it)),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.outline)
            }
        }
    }
}
