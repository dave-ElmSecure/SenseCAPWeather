package org.davemercer.sensecapweather.ui

import android.content.Context
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.networking.SenseCAPException
import org.davemercer.sensecapweather.networking.ServiceException

/** Which service an error came from, for its message. */
enum class Service { SENSECAP, OPEN_METEO, NWS }

/**
 * The user-facing text for a failed request — the Android equivalent of each iOS error enum's
 * `errorDescription`.
 * @param context for string resources.
 * @param error what was thrown.
 * @param service who it came from (ignored for [SenseCAPException], which is SenseCAP's own).
 * @return one translated sentence.
 */
fun errorMessage(context: Context, error: Throwable, service: Service = Service.SENSECAP): String {
    val detail = error.cause?.localizedMessage ?: error.localizedMessage ?: error.javaClass.simpleName
    return when (error) {
        is SenseCAPException.Http -> error.msg ?: context.getString(R.string.error_sensecap_http, error.code)
        is SenseCAPException.Network -> context.getString(R.string.error_sensecap_network, detail)
        is SenseCAPException.Decoding -> context.getString(R.string.error_sensecap_decoding, detail)
        is SenseCAPException.Api -> error.message.orEmpty()
        is SenseCAPException.MalformedResponse -> context.getString(R.string.error_sensecap_malformed)
        is SenseCAPException.NoDeviceRecord -> context.getString(R.string.error_sensecap_no_device, error.deviceEUI)
        is SenseCAPException.NoPosition -> context.getString(R.string.error_sensecap_no_position)
        is ServiceException.Http -> when (service) {
            Service.NWS -> context.getString(R.string.error_nws_http, error.code)
            else -> context.getString(R.string.error_open_meteo_http, error.code)
        }
        is ServiceException.Network -> when (service) {
            Service.NWS -> context.getString(R.string.error_nws_network, detail)
            else -> context.getString(R.string.error_open_meteo_network, detail)
        }
        is ServiceException.Malformed -> when (service) {
            Service.NWS -> context.getString(R.string.error_nws_malformed)
            else -> context.getString(R.string.error_open_meteo_malformed)
        }
        is ServiceException.NoForecastForLocation -> context.getString(R.string.error_nws_no_forecast)
        else -> detail
    }
}
