package org.davemercer.sensecapweather.widget

import android.content.Context
import androidx.glance.appwidget.updateAll
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import org.davemercer.sensecapweather.SenseCAPApplication
import org.davemercer.sensecapweather.networking.SenseCAPClient
import java.util.concurrent.TimeUnit
import kotlin.coroutines.cancellation.CancellationException

/**
 * Fetches the latest readings for the widget (the iOS widget's 15-minute timeline reload) and
 * redraws every widget instance.
 */
class WidgetRefreshWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    /**
     * One refresh: fetch the latest readings (or record why not), cache them, redraw every widget.
     * @return always success — a failed fetch is shown on the widget, and the next period retries.
     */
    override suspend fun doWork(): Result {
        val app = applicationContext as SenseCAPApplication
        val units = app.settings.units.value
        val credentials = app.credentials.credentials.value
        val entry = if (credentials == null) {
            WidgetEntry(emptyMap(), null, units, WidgetEntry.Problem.NOT_SET_UP)
        } else {
            try {
                val readings = SenseCAPClient(credentials).fetchLatestReadings()
                if (readings.isEmpty()) WidgetEntry.afterFailure(WidgetStore.entries(app).value, units)
                else WidgetEntry.fromReadings(readings, units)
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                WidgetEntry.afterFailure(WidgetStore.entries(app).value, units)
            }
        }
        WidgetStore.saveEntry(app, entry)
        WeatherWidget().updateAll(app)
        return Result.success()
    }

    companion object {
        /** Refresh interval, minutes (WorkManager's minimum, matching weatherWidgetRefreshMinutes). */
        const val REFRESH_MINUTES = 15L
        /** Unique name of the periodic refresh job. */
        private const val PERIODIC = "widget-refresh"

        /** Unique name of the one-off "refresh now" job. */
        private const val ONE_SHOT = "widget-refresh-now"

        /** Only run when there's a network connection. */
        private val network = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        /** Starts the 15-minute refresh (kept if already scheduled). */
        fun schedule(context: Context) {
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                PERIODIC, ExistingPeriodicWorkPolicy.KEEP,
                PeriodicWorkRequestBuilder<WidgetRefreshWorker>(REFRESH_MINUTES, TimeUnit.MINUTES).setConstraints(network).build(),
            )
        }

        /** Refreshes once, now. */
        fun refreshNow(context: Context) {
            WorkManager.getInstance(context).enqueueUniqueWork(
                ONE_SHOT, ExistingWorkPolicy.REPLACE, OneTimeWorkRequestBuilder<WidgetRefreshWorker>().setConstraints(network).build(),
            )
        }

        /** Stops refreshing (last widget removed). */
        fun cancel(context: Context) {
            WorkManager.getInstance(context).cancelUniqueWork(PERIODIC)
        }
    }
}
