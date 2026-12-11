package org.davemercer.sensecapweather.widget

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.davemercer.sensecapweather.models.DevicePosition

/**
 * The widget's cache: the last [WidgetEntry] and the station position (for sunrise/sunset), in
 * their own preferences file. No secrets: the worker reads credentials from the app's own
 * Keystore-backed store, since the widget runs in the app's process (unlike iOS, no hand-over).
 */
object WidgetStore {
    /** The widget's own preferences file (shared_prefs/widget.xml). */
    private const val PREFS = "widget"

    /** Key of the cached [WidgetEntry], stored as its JSON. */
    private const val KEY_ENTRY = "entry"

    /** Key of the station latitude, degrees (−90…90). */
    private const val KEY_LAT = "latitude"

    /** Key of the station longitude, degrees (−180…180). */
    private const val KEY_LON = "longitude"

    /** @return the widget's preferences file. */
    private fun prefs(context: Context) = context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /**
     * The live entry, published so a running Glance session redraws when the worker saves a new
     * one (a value read once in provideGlance would stay stale for the session's lifetime).
     * Null until first read from disk.
     */
    @Volatile private var flow: MutableStateFlow<WidgetEntry?>? = null

    /** @return the entry flow, seeded from disk on first use; its value is null before the first refresh. */
    @Synchronized
    fun entries(context: Context): StateFlow<WidgetEntry?> =
        flow ?: MutableStateFlow(prefs(context).getString(KEY_ENTRY, null)?.let(WidgetEntry::fromJson)).also { flow = it }

    /** Saves [entry] and publishes it to any running widget session. */
    fun saveEntry(context: Context, entry: WidgetEntry) {
        prefs(context).edit().putString(KEY_ENTRY, entry.toJson()).apply()
        (entries(context) as MutableStateFlow).value = entry
    }

    /** The station position, or null when unknown. */
    fun position(context: Context): DevicePosition? {
        val p = prefs(context)
        if (!p.contains(KEY_LAT) || !p.contains(KEY_LON)) return null
        return DevicePosition(p.getFloat(KEY_LAT, 0f).toDouble(), p.getFloat(KEY_LON, 0f).toDouble())
    }

    /**
     * Remembers the station position for the widget's sunrise/sunset row.
     * @param position the station position, or null to forget it.
     */
    fun savePosition(context: Context, position: DevicePosition?) {
        val e = prefs(context).edit()
        if (position == null) e.remove(KEY_LAT).remove(KEY_LON) else e.putFloat(KEY_LAT, position.latitude.toFloat()).putFloat(KEY_LON, position.longitude.toFloat())
        e.apply()
    }

    /** Forgets everything (credentials reset). */
    fun clear(context: Context) {
        prefs(context).edit().clear().apply()
        (entries(context) as MutableStateFlow).value = null
    }
}
