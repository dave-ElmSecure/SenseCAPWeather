package org.davemercer.sensecapweather.networking

import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.davemercer.sensecapweather.models.Credentials
import org.davemercer.sensecapweather.models.DailySummary
import org.davemercer.sensecapweather.models.DeviceInfo
import org.davemercer.sensecapweather.models.DevicePosition
import org.davemercer.sensecapweather.models.HistoryPoint
import org.davemercer.sensecapweather.models.HistoryRange
import org.davemercer.sensecapweather.models.MeasurementInfo
import org.davemercer.sensecapweather.models.RainAccumulation
import org.davemercer.sensecapweather.models.Reading
import org.davemercer.sensecapweather.models.StationStatus
import org.davemercer.sensecapweather.models.Trend
import org.davemercer.sensecapweather.models.ValueRange
import org.davemercer.sensecapweather.models.WindRose
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.time.Instant
import java.time.format.DateTimeParseException
import kotlin.coroutines.cancellation.CancellationException
import kotlin.math.max
import kotlin.math.roundToLong

/** Why a SenseCAP request failed. The UI turns each into a translated message. */
sealed class SenseCAPException(message: String?, cause: Throwable? = null) : Exception(message, cause) {
    /** A non-200 HTTP status; [msg] is SenseCAP's own message when the body carried one. */
    class Http(val code: Int, val msg: String?) : SenseCAPException(msg ?: "HTTP $code")

    /** The request never got a response. */
    class Network(cause: Throwable) : SenseCAPException(cause.message, cause)

    /** The response wasn't the JSON expected. */
    class Decoding(cause: Throwable) : SenseCAPException(cause.message, cause)

    /** An app-level error (HTTP 200 with `code != "0"`); the message is SenseCAP's `msg`. */
    class Api(message: String) : SenseCAPException(message)

    /** The JSON parsed but wasn't the expected shape. */
    class MalformedResponse : SenseCAPException("unexpected response shape")

    /** `view_devices` returned no record for this EUI. */
    class NoDeviceRecord(val deviceEUI: String) : SenseCAPException("no device record for $deviceEUI")

    /** The device has no position on SenseCAP (set one in the SenseCAP Portal). */
    class NoPosition : SenseCAPException("no position on file")
}

/**
 * The SenseCAP HTTP API client — a port of ios/SenseCAP_Weather/Networking/SenseCAPClient.swift.
 * Device Data endpoints are GET + query string; `view_devices`/`view_device_running_status` are
 * POST + JSON. Auth is HTTP Basic `apiID:apiKey`. Every response's `code` is checked.
 * @param credentials the station's credentials.
 * @param http the OkHttp client (tests inject one).
 * @param baseUrl the API root (tests point it at a mock server).
 */
class SenseCAPClient(
    private val credentials: Credentials,
    private val http: OkHttpClient = Http.client,
    private val baseUrl: String = HOST,
) {
    /**
     * The latest reading of every measurement, in priority order, with Rain Accumulation replaced by
     * its rolling 24-hour total (one extra history request) — or omitted if that request fails.
     * @return the readings; empty when the station has none.
     * @throws SenseCAPException on any failure of the main request.
     */
    suspend fun fetchLatestReadings(): List<Reading> {
        val body = get("view_latest_telemetry_data", mapOf("device_eui" to credentials.deviceEUI))
        val decoded = try {
            json.decodeFromString(LatestTelemetryResponse.serializer(), body)
        } catch (e: Exception) {
            throw SenseCAPException.Decoding(e)
        }
        if (decoded.code != "0") throw SenseCAPException.Api(decoded.msg ?: "SenseCAP returned an error")
        val readings = decoded.data.orEmpty().flatMap { it.points.orEmpty() }.mapNotNull { point ->
            val value = point.measurementValue ?: return@mapNotNull null
            Reading(point.measurementId, MeasurementInfo.info(point.measurementId).unit, value, parseInstant(point.time) ?: Instant.EPOCH)
        }.sortedWith(compareBy(MeasurementInfo.sortComparator) { it.measurementID }).toMutableList()

        val rainIndex = readings.indexOfFirst { it.measurementID == RainAccumulation.MEASUREMENT_ID }
        if (rainIndex >= 0) {
            try {
                val history = fetchHistory(RainAccumulation.MEASUREMENT_ID, HistoryRange.DAY)
                readings[rainIndex] = readings[rainIndex].copy(value = RainAccumulation.rollingTotal(history.map { it.value }))
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                readings.removeAt(rainIndex)
            }
        }
        return readings
    }

    /**
     * One all-measurements request for the last 24 hours: each tile's low/high, the 3-hour trends and
     * the raw series. Rain's low/high come from a second request, as trailing-24h totals (skipped on failure).
     * @return the summary.
     * @throws SenseCAPException on failure of the main request.
     */
    suspend fun fetchDailySummary(): DailySummary {
        val now = Instant.now()
        val start = now.minusSeconds(HistoryRange.DAY.spanSeconds)
        val body = get(
            "list_telemetry_data",
            mapOf(
                "device_eui" to credentials.deviceEUI,
                "time_start" to start.toEpochMilli().toString(),
                "time_end" to now.toEpochMilli().toString(),
                "limit" to DAILY_EXTREMES_LIMIT.toString(),
            ),
        )
        var summary = parseDailySummary(body).copy(series = parseSeries(body))
        try {
            val raw = fetchHistory(RainAccumulation.MEASUREMENT_ID, HistoryRange.DAY, RainAccumulation.TRAILING_WINDOW_SECONDS)
            val totals = RainAccumulation.trailingTotals(raw, displayStart = start)
            ValueRange.of(totals.map { it.value })?.let {
                summary = summary.copy(extremes = summary.extremes + (RainAccumulation.MEASUREMENT_ID to it))
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Rain's low/high is simply left out this cycle.
        }
        return summary
    }

    /**
     * Every measurement's readings between two times (one request; used by Records for past days).
     * @param start window start.
     * @param end window end.
     * @return readings by measurement_id, oldest first.
     */
    suspend fun fetchSeries(start: Instant, end: Instant): Map<String, List<HistoryPoint>> = parseSeries(
        get(
            "list_telemetry_data",
            mapOf(
                "device_eui" to credentials.deviceEUI,
                "time_start" to start.toEpochMilli().toString(),
                "time_end" to end.toEpochMilli().toString(),
                "limit" to DAILY_EXTREMES_LIMIT.toString(),
            ),
        ),
    )

    /**
     * The station's online/battery/report-interval status (`view_device_running_status`).
     * @return the status.
     * @throws SenseCAPException on failure.
     */
    suspend fun fetchStationStatus(): StationStatus =
        parseStationStatus(post("view_device_running_status", JSONObject().put("device_euis", JSONArray().put(credentials.deviceEUI))))

    /**
     * The station's SenseCAP position and name (`view_devices`).
     * @return the device info.
     * @throws SenseCAPException.NoPosition when no position is on file, or another SenseCAPException.
     */
    suspend fun fetchDeviceInfo(): DeviceInfo =
        parseDeviceInfo(post("view_devices", JSONObject().put("device_euis", JSONArray().put(credentials.deviceEUI))), credentials.deviceEUI)

    /**
     * One measurement's history.
     * @param measurementID the measurement.
     * @param range how far back.
     * @param leadInSeconds extra history before the range (≥ 0), e.g. 24 h so the first rain point has a full window.
     * @param limit readings to ask for over the range, or null for the range's default; scaled up by the lead-in.
     * @return points oldest first; empty when SenseCAP has none.
     * @throws SenseCAPException on failure.
     */
    suspend fun fetchHistory(
        measurementID: String,
        range: HistoryRange,
        leadInSeconds: Long = 0,
        limit: Int? = null,
    ): List<HistoryPoint> {
        val now = Instant.now()
        val span = range.spanSeconds + max(0, leadInSeconds)
        val start = now.minusSeconds(span)
        val scaledLimit = ((limit ?: range.limit).toDouble() * span / range.spanSeconds).roundToLong()
        val body = get(
            "list_telemetry_data",
            mapOf(
                "device_eui" to credentials.deviceEUI,
                "measurement_id" to measurementID,
                "time_start" to start.toEpochMilli().toString(),
                "time_end" to now.toEpochMilli().toString(),
                "limit" to scaledLimit.toString(),
            ),
        )
        return parseSeries(body).values.flatten().sortedBy { it.date }
    }

    /**
     * The Wind Rose for a range: Wind Direction and Wind Speed histories, fetched in parallel.
     * @param range the rose's range.
     * @return the binned rose.
     */
    suspend fun fetchWindRose(range: HistoryRange): WindRose = coroutineScope {
        val limit = WindRose.limit(range)
        val directions = async { fetchHistory(WindRose.DIRECTION_ID, range, limit = limit) }
        val speeds = async { fetchHistory(WindRose.SPEED_ID, range, limit = limit) }
        WindRose.from(directions.await(), speeds.await())
    }

    /** Basic-auth header value for these credentials. */
    private val authorization: String
        get() = okhttp3.Credentials.basic(credentials.apiID, credentials.apiKey)

    /**
     * GETs an endpoint.
     * @param endpoint path under the API root.
     * @param query query parameters.
     * @return the response body text.
     */
    private suspend fun get(endpoint: String, query: Map<String, String>): String {
        val url = "$baseUrl/$endpoint".toHttpUrl().newBuilder().apply {
            query.forEach { (k, v) -> addQueryParameter(k, v) }
        }.build()
        return send(Request.Builder().url(url).header("Authorization", authorization).build())
    }

    /**
     * POSTs a JSON body to an endpoint.
     * @param endpoint path under the API root.
     * @param body the JSON body.
     * @return the response body text.
     */
    private suspend fun post(endpoint: String, body: JSONObject): String = send(
        Request.Builder()
            .url("$baseUrl/$endpoint")
            .header("Authorization", authorization)
            .post(body.toString().toRequestBody("application/json".toMediaType()))
            .build(),
    )

    /**
     * Sends a request; non-200 statuses become [SenseCAPException.Http].
     * @return the body text.
     */
    private suspend fun send(request: Request): String {
        val response = try {
            http.newCall(request).await()
        } catch (e: IOException) {
            throw SenseCAPException.Network(e)
        }
        response.use {
            val text = it.body.string()
            if (it.code != 200) {
                val msg = runCatching { JSONObject(text).optString("msg").takeIf { m -> m.isNotEmpty() } }.getOrNull()
                throw SenseCAPException.Http(it.code, msg)
            }
            return text
        }
    }

    companion object {
        /** SenseCAP's global API root. */
        const val HOST = "https://sensecap.seeed.cc/openapi"

        /** Readings requested for the all-measurements 24h summary. */
        const val DAILY_EXTREMES_LIMIT = 4000

        /** Measurements left out of the tiles' low/high: Wind Direction (meaningless) and rain (computed separately). */
        val EXTREMES_EXCLUDED_IDS = setOf("4104", RainAccumulation.MEASUREMENT_ID)

        /** Lenient JSON decoding for the latest-readings response. */
        private val json = Json { ignoreUnknownKeys = true }

        /**
         * Parses an ISO 8601 time, with or without fractional seconds, in UTC ("Z") or with a
         * numeric offset ("+01:00"), as iOS's ISO8601DateFormatter does. OffsetDateTime, not
         * Instant.parse: Android 10–13's java.time rejects offsets in Instant.parse.
         * @return the instant, or null when unparseable.
         */
        fun parseInstant(text: String): Instant? = try {
            java.time.OffsetDateTime.parse(text).toInstant()
        } catch (_: DateTimeParseException) {
            null
        }

        /**
         * Parses a SenseCAP JSON body and checks its `code`.
         * @return the root object.
         * @throws SenseCAPException.MalformedResponse when it isn't a JSON object with a string code.
         * @throws SenseCAPException.Api when `code != "0"`.
         */
        private fun checkedRoot(body: String): JSONObject {
            val root = try {
                JSONObject(body)
            } catch (_: Exception) {
                throw SenseCAPException.MalformedResponse()
            }
            val code = root.opt("code") as? String ?: throw SenseCAPException.MalformedResponse()
            if (code != "0") throw SenseCAPException.Api(root.optString("msg").ifEmpty { "SenseCAP returned an error" })
            return root
        }

        /**
         * Walks `list_telemetry_data`'s positional `data.list = [[meta…], [series…]]` shape into
         * (measurement_id, series) pairs, where each series entry is [value, time].
         * @return pairs in response order; empty when the list is missing or short.
         */
        private fun walkList(root: JSONObject): List<Pair<String, List<HistoryPoint>>> {
            val list = root.optJSONObject("data")?.optJSONArray("list") ?: return emptyList()
            if (list.length() < 2) return emptyList()
            val metadata = list.optJSONArray(0) ?: return emptyList()
            val seriesLists = list.optJSONArray(1) ?: return emptyList()
            val result = mutableListOf<Pair<String, List<HistoryPoint>>>()
            for (i in 0 until minOf(metadata.length(), seriesLists.length())) {
                val meta = metadata.optJSONArray(i) ?: continue
                if (meta.length() < 2) continue
                val id = meta.opt(1)?.let { if (it is Number) it.toLong().toString() else it.toString() }.orEmpty()
                if (id.isEmpty()) continue
                val series = seriesLists.optJSONArray(i) ?: continue
                val points = mutableListOf<HistoryPoint>()
                for (j in 0 until series.length()) {
                    val pair = series.optJSONArray(j) ?: continue
                    if (pair.length() != 2) continue
                    val value = (pair.opt(0) as? Number)?.toDouble() ?: continue
                    val time = parseInstant(pair.opt(1) as? String ?: continue) ?: continue
                    points.add(HistoryPoint(time, value))
                }
                result.add(id to points)
            }
            return result
        }

        /**
         * Builds each measurement's 24h low/high and the 3-hour trends from an all-measurements response.
         * @param body the response text.
         * @return the summary (no series).
         * @throws SenseCAPException on an error code or bad JSON.
         */
        fun parseDailySummary(body: String): DailySummary {
            val root = checkedRoot(body)
            val values = mutableMapOf<String, MutableList<Double>>()
            val points = mutableMapOf<String, MutableList<HistoryPoint>>()
            for ((id, series) in walkList(root)) {
                if (id !in EXTREMES_EXCLUDED_IDS) values.getOrPut(id) { mutableListOf() }.addAll(series.map { it.value })
                if (id in Trend.steadyThresholds) points.getOrPut(id) { mutableListOf() }.addAll(series)
            }
            val trends = points.mapNotNull { (id, p) -> Trend.trend(p.sortedBy { it.date })?.let { id to it } }.toMap()
            val extremes = values.mapNotNull { (id, v) -> ValueRange.of(v)?.let { id to it } }.toMap()
            return DailySummary(extremes, trends)
        }

        /**
         * Every measurement's readings from a `list_telemetry_data` response.
         * @param body the response text.
         * @return readings by measurement_id, each oldest first.
         * @throws SenseCAPException on an error code or bad JSON.
         */
        fun parseSeries(body: String): Map<String, List<HistoryPoint>> {
            val result = mutableMapOf<String, MutableList<HistoryPoint>>()
            for ((id, series) in walkList(checkedRoot(body))) result.getOrPut(id) { mutableListOf() }.addAll(series)
            return result.mapValues { (_, v) -> v.sortedBy { it.date } }
        }

        /**
         * @param body a `view_device_running_status` response.
         * @return the first device's status; a report frequency ≤ 0 means unknown.
         * @throws SenseCAPException.MalformedResponse when there's no device in it.
         */
        fun parseStationStatus(body: String): StationStatus {
            val device = checkedRoot(body).optJSONArray("data")?.optJSONObject(0) ?: throw SenseCAPException.MalformedResponse()
            val frequency = (device.opt("report_frequency") as? Number)?.toInt() ?: 0
            return StationStatus(
                isOnline = (device.opt("online_status") as? Number)?.toInt() != 0,
                isBatteryLow = (device.opt("battery_status") as? Number)?.toInt() == 0,
                batteryPercent = (device.opt("battery_digit") as? Number)?.toInt(),
                reportIntervalMinutes = frequency.takeIf { it > 0 },
            )
        }

        /**
         * @param body a `view_devices` response.
         * @param deviceEUI the EUI asked about, for the error.
         * @return the first device's position and trimmed name (null when blank).
         * @throws SenseCAPException.NoDeviceRecord / NoPosition, or another SenseCAPException.
         */
        fun parseDeviceInfo(body: String, deviceEUI: String): DeviceInfo {
            val first = checkedRoot(body).optJSONArray("data")?.optJSONObject(0) ?: throw SenseCAPException.NoDeviceRecord(deviceEUI)
            val position = first.optJSONObject("position") ?: throw SenseCAPException.NoPosition()
            val latitude = (position.opt("latitude") as? Number)?.toDouble() ?: throw SenseCAPException.NoPosition()
            val longitude = (position.opt("longitude") as? Number)?.toDouble() ?: throw SenseCAPException.NoPosition()
            val name = (first.opt("device_name") as? String)?.trim()?.takeIf { it.isNotEmpty() }
            return DeviceInfo(DevicePosition(latitude, longitude), name)
        }
    }
}
