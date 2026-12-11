package org.davemercer.sensecapweather.ui

import android.annotation.SuppressLint
import android.content.Context
import android.location.LocationManager
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.models.DevicePosition
import kotlin.coroutines.resume

/**
 * One-shot coarse location for the Local Forecast page — the counterpart of LocationProvider.swift,
 * using the platform LocationManager (no Google Play services dependency).
 */
object LocationProvider {
    /** Give up after this long, milliseconds. */
    private const val TIMEOUT_MS = 20_000L

    /** A location failure with a user-facing message. */
    class LocationException(message: String) : Exception(message)

    /** Whether coarse location has been granted. */
    fun hasPermission(context: Context): Boolean =
        ContextCompat.checkSelfPermission(context, android.Manifest.permission.ACCESS_COARSE_LOCATION) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED

    /**
     * @return the device's current position (a recent last-known fix when a fresh one times out).
     * @throws LocationException when permission is missing or no fix is available.
     */
    @SuppressLint("MissingPermission")
    suspend fun current(context: Context): DevicePosition {
        if (!hasPermission(context)) throw LocationException(context.getString(R.string.location_denied))
        val manager = context.getSystemService(LocationManager::class.java)
        val provider = listOf(LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER, LocationManager.PASSIVE_PROVIDER)
            .firstOrNull { manager.isProviderEnabled(it) }
            ?: throw LocationException(context.getString(R.string.location_unavailable))
        val fresh = withTimeoutOrNull(TIMEOUT_MS) {
            suspendCancellableCoroutine { continuation ->
                val signal = androidx.core.os.CancellationSignal()
                continuation.invokeOnCancellation { signal.cancel() }
                // The main executor: the callback only resumes the coroutine, so no thread of its own is needed (and none leaks).
                LocationManagerCompat.getCurrentLocation(manager, provider, signal, ContextCompat.getMainExecutor(context)) {
                    if (continuation.isActive) continuation.resume(it)
                }
            }
        }
        val location = fresh ?: manager.getLastKnownLocation(provider)
            ?: throw LocationException(context.getString(R.string.location_unavailable))
        return DevicePosition(location.latitude, location.longitude)
    }
}
