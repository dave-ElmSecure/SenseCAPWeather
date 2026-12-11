package org.davemercer.sensecapweather.indicator

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.le.ScanResult
import android.content.Context
import android.os.Build
import com.espressif.provisioning.DeviceConnectionEvent
import com.espressif.provisioning.ESPConstants
import com.espressif.provisioning.ESPDevice
import com.espressif.provisioning.ESPProvisionManager
import com.espressif.provisioning.listeners.BleScanListener
import com.espressif.provisioning.listeners.ProvisionListener
import com.espressif.provisioning.listeners.ResponseListener
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.suspendCancellableCoroutine
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.models.Credentials
import org.greenrobot.eventbus.EventBus
import org.greenrobot.eventbus.Subscribe
import org.greenrobot.eventbus.ThreadMode
import org.json.JSONObject
import java.util.Locale
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** The language tag the Indicator is told to use (the firmware's i18n_lang_from_tag accepts these). */
object IndicatorLanguage {
    /** Languages the app is translated into, besides English and Portuguese. */
    private val SIMPLE = setOf("fr", "de", "es", "it", "nl")

    /**
     * @param locale the app's current locale.
     * @return "fr"/"de"/"es"/"it"/"nl", "pt-BR" for Brazil, "pt-PT" for other Portuguese, else "en".
     */
    fun tag(locale: Locale): String = when {
        locale.language in SIMPLE -> locale.language
        locale.language == "pt" -> if (locale.country == "BR") "pt-BR" else "pt-PT"
        else -> "en"
    }
}

/** A pairing failure with a user-facing message. */
class IndicatorProvisioningException(message: String) : Exception(message)

/**
 * One Indicator advertising over BLE.
 * @property name its advertised name, e.g. "PROV_1A2B3C".
 */
data class DiscoveredIndicator(val name: String, val device: BluetoothDevice, val serviceUuid: String)

/**
 * Pairs a SenseCAP Indicator over Espressif's BLE wifi_provisioning/protocomm protocol — the
 * Android counterpart of IndicatorProvisioningClient.swift, using Espressif's own Android library:
 * Security 1 with proof-of-possession "abcd1234", the SenseCAP credentials (and app language) sent
 * to the "sensecap-creds" custom endpoint first, then Wi-Fi.
 */
class IndicatorProvisioningClient(private val context: Context) {
    private val manager = ESPProvisionManager.getInstance(context.applicationContext)
    private val _discovered = MutableStateFlow<List<DiscoveredIndicator>>(emptyList())
    private val _scanning = MutableStateFlow(false)

    /** Indicators found by the current/last scan. */
    val discovered: StateFlow<List<DiscoveredIndicator>> = _discovered

    /** Whether a scan is running. */
    val scanning: StateFlow<Boolean> = _scanning

    /** Permissions BLE scanning and connecting need on this Android version. */
    val requiredPermissions: Array<String>
        get() = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
        } else {
            arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
        }

    /** Starts a BLE scan for devices named "PROV_…" (needs [requiredPermissions]). */
    @SuppressLint("MissingPermission")
    fun startScanning() {
        _discovered.value = emptyList()
        _scanning.value = true
        manager.searchBleEspDevices(DEVICE_PREFIX, object : BleScanListener {
            override fun scanStartFailed() { _scanning.value = false }
            override fun onPeripheralFound(device: BluetoothDevice, scanResult: ScanResult) {
                val name = scanResult.scanRecord?.deviceName ?: return
                val uuid = scanResult.scanRecord?.serviceUuids?.firstOrNull()?.toString() ?: return
                if (_discovered.value.none { it.name == name }) _discovered.value = _discovered.value + DiscoveredIndicator(name, device, uuid)
            }
            override fun scanCompleted() { _scanning.value = false }
            override fun onFailure(e: Exception) { _scanning.value = false }
        })
    }

    /** Stops scanning. */
    @SuppressLint("MissingPermission")
    fun stopScanning() {
        runCatching { manager.stopBleScan() }
        _scanning.value = false
    }

    /**
     * Connects, sends the SenseCAP credentials, then the Wi-Fi network.
     * @throws IndicatorProvisioningException with a translated message on any failure.
     */
    suspend fun provision(credentials: Credentials, ssid: String, passPhrase: String, indicator: DiscoveredIndicator) {
        val device = manager.createESPDevice(ESPConstants.TransportType.TRANSPORT_BLE, ESPConstants.SecurityType.SECURITY_1)
        device.proofOfPossession = PROOF_OF_POSSESSION
        try {
            connect(device, indicator)
            sendCredentials(device, credentials)
            provisionWiFi(device, ssid, passPhrase)
        } finally {
            runCatching { device.disconnectDevice() }
        }
    }

    /** Waits for the library's DeviceConnectionEvent after connecting. */
    @SuppressLint("MissingPermission")
    private suspend fun connect(device: ESPDevice, indicator: DiscoveredIndicator) = suspendCancellableCoroutine { continuation ->
        val subscriber = object {
            @Subscribe(threadMode = ThreadMode.MAIN)
            fun onEvent(event: DeviceConnectionEvent) {
                EventBus.getDefault().unregister(this)
                if (!continuation.isActive) return
                when (event.eventType) {
                    ESPConstants.EVENT_DEVICE_CONNECTED -> continuation.resume(Unit)
                    ESPConstants.EVENT_DEVICE_DISCONNECTED -> continuation.resumeWithException(
                        IndicatorProvisioningException(context.getString(R.string.indicator_connect_failed, context.getString(R.string.indicator_disconnected))),
                    )
                    else -> continuation.resumeWithException(
                        IndicatorProvisioningException(context.getString(R.string.indicator_connect_failed, context.getString(R.string.indicator_could_not_connect))),
                    )
                }
            }
        }
        EventBus.getDefault().register(subscriber)
        continuation.invokeOnCancellation { runCatching { EventBus.getDefault().unregister(subscriber) } }
        device.connectBLEDevice(indicator.device, indicator.serviceUuid)
    }

    /** Sends the credentials JSON; the firmware answers "SUCCESS". */
    private suspend fun sendCredentials(device: ESPDevice, credentials: Credentials) = suspendCancellableCoroutine { continuation ->
        val payload = JSONObject()
            .put("device_eui", credentials.deviceEUI)
            .put("api_id", credentials.apiID)
            .put("api_key", credentials.apiKey)
            .put("language", IndicatorLanguage.tag(context.resources.configuration.locales[0]))
            .toString().toByteArray(Charsets.UTF_8)
        device.sendDataToCustomEndPoint(CUSTOM_ENDPOINT, payload, object : ResponseListener {
            override fun onSuccess(returnData: ByteArray?) {
                val reply = returnData?.toString(Charsets.UTF_8)?.trim('\u0000').orEmpty()
                if (!continuation.isActive) return
                if (reply == "SUCCESS") continuation.resume(Unit)
                else continuation.resumeWithException(IndicatorProvisioningException(
                    context.getString(R.string.indicator_credentials_rejected, reply.ifEmpty { context.getString(R.string.indicator_no_response) }),
                ))
            }

            override fun onFailure(e: Exception) {
                if (continuation.isActive) continuation.resumeWithException(IndicatorProvisioningException(
                    context.getString(R.string.indicator_credentials_rejected, e.localizedMessage.orEmpty()),
                ))
            }
        })
    }

    /** Sends the Wi-Fi network and waits for the Indicator to join it. */
    private suspend fun provisionWiFi(device: ESPDevice, ssid: String, passPhrase: String) = suspendCancellableCoroutine { continuation ->
        fun fail(message: String?) {
            if (continuation.isActive) continuation.resumeWithException(IndicatorProvisioningException(
                context.getString(R.string.indicator_wifi_failed, message.orEmpty()),
            ))
        }
        device.provision(ssid, passPhrase, object : ProvisionListener {
            override fun createSessionFailed(e: Exception) = fail(e.localizedMessage)
            override fun wifiConfigSent() = Unit
            override fun wifiConfigFailed(e: Exception) = fail(e.localizedMessage)
            override fun wifiConfigApplied() = Unit
            override fun wifiConfigApplyFailed(e: Exception) = fail(e.localizedMessage)
            override fun provisioningFailedFromDevice(failureReason: ESPConstants.ProvisionFailureReason) = fail(failureReason.name)
            override fun deviceProvisioningSuccess() { if (continuation.isActive) continuation.resume(Unit) }
            override fun onProvisioningFailed(e: Exception) = fail(e.localizedMessage)
        })
    }

    private companion object {
        /** Advertised-name prefix of an Indicator in pairing mode. */
        const val DEVICE_PREFIX = "PROV_"

        /** Proof of possession the firmware is built with (indicator/main/net/provisioning.c). */
        const val PROOF_OF_POSSESSION = "abcd1234"

        /** The firmware's custom endpoint for SenseCAP credentials. */
        const val CUSTOM_ENDPOINT = "sensecap-creds"
    }
}
