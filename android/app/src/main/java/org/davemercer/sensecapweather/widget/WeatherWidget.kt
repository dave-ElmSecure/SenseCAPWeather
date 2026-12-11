package org.davemercer.sensecapweather.widget

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.LocalContext
import androidx.glance.LocalSize
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.padding
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import org.davemercer.sensecapweather.MainActivity
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.models.Astronomy
import org.davemercer.sensecapweather.ui.Format

/** The small layout's minimum size (about 2×2 cells), like the iOS widget's systemSmall. */
private val SMALL = DpSize(110.dp, 110.dp)

/** The medium layout's minimum size (about 4×2 cells), like systemMedium; at this width or more the extra column shows. */
private val MEDIUM = DpSize(250.dp, 110.dp)

/**
 * The home-screen widget: temperature, humidity and wind, plus rain, pressure, UV and sunrise/sunset
 * when there's room — a Glance port of ios/Widgets/Shared/WeatherWidget.swift. Data comes from
 * [WidgetRefreshWorker] every 15 minutes and after each dashboard refresh; tapping opens the app.
 */
class WeatherWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Responsive(setOf(SMALL, MEDIUM))

    /**
     * Starts a widget session that redraws whenever [WidgetStore] publishes a new entry.
     * @param context any context.
     * @param id the widget instance.
     */
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val entries = WidgetStore.entries(context)
        provideContent {
            val entry by entries.collectAsState()
            val position = WidgetStore.position(context)
            GlanceTheme { WidgetContent(entry, position?.let { Astronomy.summary(it.latitude, it.longitude) }) }
        }
    }
}

/** The widget's provider entry point (declared in the manifest). */
class WeatherWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = WeatherWidget()

    /** First widget placed: start the 15-minute refresh. */
    override fun onEnabled(context: Context) {
        super.onEnabled(context)
        WidgetRefreshWorker.schedule(context)
    }

    /** Last widget removed: stop refreshing. */
    override fun onDisabled(context: Context) {
        super.onDisabled(context)
        WidgetRefreshWorker.cancel(context)
    }
}

/**
 * The widget's body: a problem/updating message, or temperature, humidity and wind, plus rain,
 * pressure, UV and sunrise/sunset when the widget is at least [MEDIUM] wide.
 * @param entry the latest cached reading, or null before the first refresh.
 * @param sun today's sun times at the station, or null when its position isn't known yet.
 */
@Composable
private fun WidgetContent(entry: WidgetEntry?, sun: Astronomy.DaySummary?) {
    val context = LocalContext.current
    val secondary = GlanceTheme.colors.onSurfaceVariant
    val primary = GlanceTheme.colors.onSurface
    Column(
        GlanceModifier.fillMaxSize().background(GlanceTheme.colors.widgetBackground).cornerRadius(16.dp).padding(12.dp)
            .clickable(actionStartActivity<MainActivity>()),
    ) {
        val problem = entry?.problem
        // Readings that did arrive stay up after a failed refresh, with a "can't reach" note.
        if (entry == null || (problem != null && entry.values.isEmpty())) {
            val message = when (problem) {
                null -> R.string.widget_updating
                WidgetEntry.Problem.UNREACHABLE -> R.string.widget_cant_reach
                WidgetEntry.Problem.NOT_SET_UP -> R.string.widget_open_to_set_up
            }
            Text(context.getString(message), style = TextStyle(color = primary, fontSize = 12.sp))
            return@Column
        }
        val wind = entry.wind { Format.compassPoint(context, it) }
        Row(GlanceModifier.fillMaxSize()) {
            Column(GlanceModifier.defaultWeight()) {
                Text(context.getString(R.string.station), style = TextStyle(color = secondary, fontSize = 12.sp))
                Text(entry.display("4097"), style = TextStyle(color = primary, fontSize = 26.sp, fontWeight = FontWeight.Medium), maxLines = 1)
                Text("${entry.display("4098")} · $wind", style = TextStyle(color = primary, fontSize = 12.sp), maxLines = 1)
                Spacer(GlanceModifier.defaultWeight())
                if (problem == WidgetEntry.Problem.UNREACHABLE) {
                    Text(context.getString(R.string.widget_cant_reach), style = TextStyle(color = secondary, fontSize = 11.sp), maxLines = 2)
                } else {
                    entry.readingTime?.let { Text(Format.time(it), style = TextStyle(color = secondary, fontSize = 11.sp)) }
                }
            }
            if (LocalSize.current.width >= MEDIUM.width) {
                Spacer(GlanceModifier.width(16.dp))
                Column(GlanceModifier.defaultWeight()) {
                    WidgetRow(context.getString(R.string.widget_rain_24h), entry.display("4213"))
                    WidgetRow(context.getString(R.string.widget_pressure), entry.display("4101"))
                    WidgetRow(context.getString(R.string.widget_uv), entry.display("4190"))
                    sun?.let {
                        val rise = it.sun.rise?.let(Format::time) ?: "—"
                        val set = it.sun.set?.let(Format::time) ?: "—"
                        WidgetRow(context.getString(R.string.widget_sun), "↑$rise ↓$set")
                    }
                }
            }
        }
    }
}

/**
 * One label/value row in the medium layout's right-hand column.
 * @param label the translated label, e.g. "Pressure".
 * @param value the formatted value, or a dash.
 */
@Composable
private fun WidgetRow(label: String, value: String) {
    Row(GlanceModifier.padding(bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = TextStyle(color = GlanceTheme.colors.onSurfaceVariant, fontSize = 12.sp))
        Spacer(GlanceModifier.defaultWeight())
        Text(value, style = TextStyle(color = GlanceTheme.colors.onSurface, fontSize = 12.sp, fontWeight = FontWeight.Medium), maxLines = 1)
    }
}
