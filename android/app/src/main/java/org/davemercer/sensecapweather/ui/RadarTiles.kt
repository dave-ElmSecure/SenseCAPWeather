package org.davemercer.sensecapweather.ui

import okhttp3.Call
import okhttp3.Callback
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.davemercer.sensecapweather.networking.RainViewerClient
import java.io.IOException
import java.time.Instant
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/**
 * One radar tile of one frame.
 * @property template the frame's URL template.
 * @property z/x/y Web Mercator tile coordinates.
 */
data class RadarTileKey(val template: String, val z: Int, val x: Int, val y: Int) {
    /** The tile's URL. */
    val url: String get() = template.replace("{z}", "$z").replace("{x}", "$x").replace("{y}", "$y")
}

/**
 * Where to draw a map tile from.
 * @property key the source tile (at most zoom 7).
 * @property shift how many zoom levels it's upscaled (0 = itself).
 * @property subX/subY which cell of the source tile, in a 2^shift grid.
 */
data class RadarSource(val key: RadarTileKey, val shift: Int, val subX: Int, val subY: Int)

/** Web Mercator tile maths for the radar overlay — a port of the Swift `RadarTiles`. */
object RadarTiles {
    /**
     * Tiles covering a rectangle of the world, in normalised coordinates (0…1 from the top-left).
     * @return (x, y) pairs, row by row.
     */
    fun tiles(minX: Double, minY: Double, maxX: Double, maxY: Double, z: Int): List<Pair<Int, Int>> {
        val n = 1 shl z
        val eps = 1e-9
        val x0 = max(0, floor(minX * n).toInt())
        val x1 = min(n - 1, floor(maxX * n - eps).toInt())
        val y0 = max(0, floor(minY * n).toInt())
        val y1 = min(n - 1, floor(maxY * n - eps).toInt())
        if (x0 > x1 || y0 > y1) return emptyList()
        return (y0..y1).flatMap { y -> (x0..x1).map { x -> x to y } }
    }

    /**
     * The source tile for a map tile: itself up to zoom 7, else a crop of its zoom-7 ancestor
     * (RainViewer's free tiles stop at 7, and deeper requests return a placeholder).
     */
    fun source(template: String, z: Int, x: Int, y: Int): RadarSource {
        val shift = max(0, z - RainViewerClient.MAX_ZOOM)
        val sx = x shr shift
        val sy = y shr shift
        return RadarSource(RadarTileKey(template, z - shift, sx, sy), shift, x - (sx shl shift), y - (sy shl shift))
    }
}

/**
 * An in-memory cache of decoded radar tiles shared by every frame — a port of the Swift
 * `RadarTileStore`. Respects RainViewer's 500 requests/minute/IP limit: a failed tile waits
 * 30 s before it's fetched again, and a 429 pauses every fetch for its Retry-After.
 * @param T the decoded image type (Bitmap in the app; raw bytes in tests).
 * @param http the OkHttp client.
 * @param now the clock (tests control it).
 * @param decode turns a 200 response's bytes into an image, or null when they aren't one.
 */
class RadarTileStore<T : Any>(
    private val http: OkHttpClient,
    private val now: () -> Instant = Instant::now,
    private val decode: (ByteArray) -> T?,
) {
    /** Guards every field below; fetch callbacks arrive on OkHttp's threads. */
    private val lock = Any()

    /** Decoded tiles, in insertion order. */
    private val images = LinkedHashMap<RadarTileKey, T>()

    /** Tiles being downloaded now, so each is requested once. */
    private val inFlight = HashSet<RadarTileKey>()

    /** Tiles that failed, and when; each is retried no sooner than 30 s later. */
    private val failed = HashMap<RadarTileKey, Instant>()

    /** After a 429, no tile is requested before this time (Retry-After, 1…3600 s); null when not paused. */
    private var pausedUntil: Instant? = null

    /** @return the cached image, or null. */
    fun image(key: RadarTileKey): T? = synchronized(lock) { images[key] }

    /** @return true when every key is loaded (vacuously for none). */
    fun hasAll(keys: Collection<RadarTileKey>): Boolean = synchronized(lock) { keys.all { it in images } }

    /** @return true when at least one key is loaded and every other has failed — a frame worth showing. */
    fun isComplete(keys: Collection<RadarTileKey>): Boolean = synchronized(lock) {
        keys.any { it in images } && keys.all { it in images || it in failed }
    }

    /**
     * Starts fetching a tile unless it's loaded, in flight, waiting to retry, or all fetches are paused.
     * @param done called (on an OkHttp thread) when a started fetch ends, either way.
     */
    fun fetch(key: RadarTileKey, done: () -> Unit) {
        val time = now()
        val start = synchronized(lock) {
            val waiting = failed[key]?.let { time.isBefore(it) } == true || pausedUntil?.let { time.isBefore(it) } == true
            val skip = key in images || key in inFlight || waiting
            if (!skip) {
                inFlight.add(key)
                failed.remove(key)
            }
            !skip
        }
        if (!start) return
        http.newCall(Request.Builder().url(key.url).build()).enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                logWarning("radar tile ${key.z}/${key.x}/${key.y} failed: $e")
                finish(key, null, null)
                done()
            }

            override fun onResponse(call: Call, response: Response) {
                response.use {
                    val image = if (it.code == 200) {
                        runCatching { decode(it.body.bytes()) }
                            .onFailure { e -> logWarning("radar tile ${key.z}/${key.x}/${key.y} undecodable: $e") }
                            .getOrNull()
                    } else {
                        logWarning("radar tile ${key.z}/${key.x}/${key.y} HTTP ${it.code}")
                        null
                    }
                    val pause = if (it.code == 429) retryAfter(it.header("Retry-After")) else null
                    finish(key, image, pause)
                }
                done()
            }
        })
    }

    /** Records a fetch's outcome; evicts the oldest images past [CAPACITY]. */
    private fun finish(key: RadarTileKey, image: T?, pauseSeconds: Long?) {
        val time = now()
        synchronized(lock) {
            inFlight.remove(key)
            if (image == null) {
                if (pauseSeconds != null) {
                    val until = time.plusSeconds(pauseSeconds)
                    pausedUntil = pausedUntil?.let { if (it.isAfter(until)) it else until } ?: until
                    failed[key] = until
                } else {
                    failed[key] = time.plusSeconds(RETRY_DELAY_SECONDS)
                }
                return
            }
            images[key] = image
            while (images.size > CAPACITY) images.remove(images.keys.first())
        }
    }

    companion object {
        /** Most tiles kept in memory (13 frames × a screenful, with room to pan). */
        const val CAPACITY = 600

        /** A failed tile waits this long before it's fetched again, seconds. */
        const val RETRY_DELAY_SECONDS = 30L

        /** Pause after a 429 without a usable Retry-After, seconds. */
        const val RATE_LIMIT_PAUSE_SECONDS = 60L

        /**
         * @param header the Retry-After value.
         * @return its seconds when 1…3600, else [RATE_LIMIT_PAUSE_SECONDS].
         */
        fun retryAfter(header: String?): Long =
            header?.trim()?.toLongOrNull()?.takeIf { it in 1..3600 } ?: RATE_LIMIT_PAUSE_SECONDS
    }
}

/** Log tag for radar warnings. */
private const val RADAR_LOG_TAG = "SenseCAPRadar"

/**
 * Logs a radar warning; tolerates JVM unit tests, where android.util.Log is a stub.
 * @param message what went wrong.
 */
internal fun logWarning(message: String) {
    runCatching { android.util.Log.w(RADAR_LOG_TAG, message) }
}
