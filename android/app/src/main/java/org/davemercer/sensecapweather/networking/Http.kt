package org.davemercer.sensecapweather.networking

import kotlinx.coroutines.suspendCancellableCoroutine
import okhttp3.Call
import okhttp3.Callback
import okhttp3.OkHttpClient
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Response
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** The app's shared OkHttp client (one connection pool for every service). */
object Http {
    /** Connect/read timeout for every request, seconds. */
    private const val TIMEOUT_SECONDS = 30L

    /** The default client every networking class uses unless a test injects another. */
    val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(TIMEOUT_SECONDS, TimeUnit.SECONDS)
            .readTimeout(TIMEOUT_SECONDS, TimeUnit.SECONDS)
            .build()
    }
}

/**
 * Runs an OkHttp call without blocking, cancelling it if the coroutine is cancelled.
 * @return the response; the caller closes it.
 * @throws IOException on a network failure.
 */
suspend fun Call.await(): Response = suspendCancellableCoroutine { continuation ->
    continuation.invokeOnCancellation { cancel() }
    enqueue(object : Callback {
        override fun onResponse(call: Call, response: Response) = continuation.resume(response)
        override fun onFailure(call: Call, e: IOException) {
            if (!continuation.isCancelled) continuation.resumeWithException(e)
        }
    })
}

/**
 * NWS asks every client for a descriptive User-Agent; each app sends its own
 * (iOS "…-iOS/1.0", macOS "…-macOS/1.0", here Android).
 */
const val NWS_USER_AGENT = "SenseCAPWeather-Android/1.0 (self-hosted personal weather dashboard)"

/** Why an NWS, Open-Meteo or RainViewer request failed. */
sealed class ServiceException(message: String?, cause: Throwable? = null) : Exception(message, cause) {
    /** A non-200 status. */
    class Http(val code: Int) : ServiceException("HTTP $code")

    /** No response (offline, DNS, timeout). */
    class Network(cause: Throwable) : ServiceException(cause.message, cause)

    /** The body wasn't the JSON shape expected. */
    class Malformed : ServiceException("unexpected response shape")

    /** NWS's /points answer had no forecast URLs (outside NWS coverage). */
    class NoForecastForLocation : ServiceException("no forecast for this location")
}

/**
 * GETs a URL and returns its body; any status other than 200 (and not in [acceptStatuses]) throws.
 * @param http the client.
 * @param url the full URL.
 * @param headers extra request headers.
 * @param acceptStatuses non-200 statuses to return as (status, body) rather than throw.
 * @return (status, body text).
 * @throws ServiceException.Network / Http.
 */
suspend fun fetchText(
    http: OkHttpClient,
    url: String,
    headers: Map<String, String> = emptyMap(),
    acceptStatuses: Set<Int> = emptySet(),
): Pair<Int, String> {
    val request = okhttp3.Request.Builder().url(url).apply { headers.forEach { (k, v) -> header(k, v) } }.build()
    val response = try {
        http.newCall(request).await()
    } catch (e: IOException) {
        throw ServiceException.Network(e)
    }
    response.use {
        if (it.code != 200 && it.code !in acceptStatuses) throw ServiceException.Http(it.code)
        return it.code to it.body.string()
    }
}

/**
 * Parses a JSON object body.
 * @return the object.
 * @throws ServiceException.Malformed when it isn't one.
 */
fun parseObject(body: String): org.json.JSONObject = try {
    org.json.JSONObject(body)
} catch (_: Exception) {
    throw ServiceException.Malformed()
}

/**
 * Builds a URL with query parameters (encoded).
 * @param base the URL without a query.
 * @param query the parameters, in order.
 * @return the full URL.
 */
fun urlWithQuery(base: String, query: List<Pair<String, String>>): String {
    val builder = (base.toHttpUrlOrNull() ?: throw ServiceException.Malformed()).newBuilder()
    query.forEach { (k, v) -> builder.addQueryParameter(k, v) }
    return builder.build().toString()
}

/**
 * Parses Open-Meteo's local-less "yyyy-MM-ddTHH:mm" times, requested in UTC.
 * @return the instant, or null.
 */
fun parseOpenMeteoTime(text: String): java.time.Instant? =
    runCatching { java.time.Instant.parse("$text:00Z") }.getOrNull()

/** Safe index into a JSON array: the element, or null when out of range or JSON null. */
fun org.json.JSONArray?.at(index: Int): Any? = this?.opt(index)?.takeIf { it != org.json.JSONObject.NULL }
