package org.davemercer.sensecapweather.networking

import okhttp3.OkHttpClient

/**
 * RainViewer's free, keyless public radar API — a port of
 * ios/SenseCAP_Weather/Networking/RainViewerClient.swift. Attribution ("Weather data by RainViewer")
 * is required wherever frames are shown.
 */
class RainViewerClient(private val http: OkHttpClient = Http.client, private val mapsUrl: String = MAPS_URL) {
    /**
     * One radar frame.
     * @property time Unix seconds the frame shows.
     * @property path the frame's path under [Maps.host].
     */
    data class Frame(val time: Long, val path: String)

    /**
     * The frame list.
     * @property host tile host, e.g. "https://tilecache.rainviewer.com".
     * @property past the past ~2 hours of frames, oldest first.
     */
    data class Maps(val host: String, val past: List<Frame>)

    /**
     * @return the current frame list.
     * @throws ServiceException on failure.
     */
    suspend fun fetchMaps(): Maps {
        val root = parseObject(fetchText(http, mapsUrl).second)
        val host = root.opt("host") as? String ?: throw ServiceException.Malformed()
        val past = root.optJSONObject("radar")?.optJSONArray("past") ?: throw ServiceException.Malformed()
        val frames = (0 until past.length()).mapNotNull { i ->
            val frame = past.optJSONObject(i) ?: return@mapNotNull null
            val time = (frame.opt("time") as? Number)?.toLong() ?: return@mapNotNull null
            val path = frame.opt("path") as? String ?: return@mapNotNull null
            Frame(time, path)
        }
        return Maps(host, frames)
    }

    companion object {
        /** The frame-list endpoint. */
        const val MAPS_URL = "https://api.rainviewer.com/public/weather-maps.json"

        /** RainViewer's free tiles stop at this zoom; deeper zooms upscale it. */
        const val MAX_ZOOM = 7

        /** Tile options: colour scheme 2, smoothed, with snow. */
        const val TILE_OPTIONS = "2/1_1"

        /** @return the frame's tile URL template with {z}/{x}/{y} placeholders, 256-px tiles. */
        fun tileTemplate(host: String, frame: Frame): String = "$host${frame.path}/256/{z}/{x}/{y}/$TILE_OPTIONS.png"
    }
}
