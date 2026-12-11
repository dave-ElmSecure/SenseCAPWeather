package org.davemercer.sensecapweather.ui

import android.annotation.SuppressLint
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Point
import android.graphics.Rect
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.delay
import org.davemercer.sensecapweather.BuildConfig
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.models.DevicePosition
import org.davemercer.sensecapweather.networking.Http
import org.davemercer.sensecapweather.networking.RainViewerClient
import org.osmdroid.config.Configuration
import org.osmdroid.tileprovider.tilesource.TileSourceFactory
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.CopyrightOverlay
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Overlay
import java.io.File
import java.time.Instant
import kotlin.coroutines.cancellation.CancellationException
import kotlin.math.PI
import kotlin.math.atan
import kotlin.math.ln
import kotlin.math.roundToInt
import kotlin.math.sinh
import kotlin.math.tan
import kotlin.math.cos

/** Frame list reload interval, ms (10 minutes; RainViewer adds a frame every 10). */
private const val RELOAD_MS = 600_000L

/** Seconds between animation frames (0.7 s, as on iOS). */
private const val FRAME_INTERVAL_MS = 700L

/** Delay before the "Waiting for radar data" banner appears, ms. */
private const val BANNER_DELAY_MS = 1_000L

/** Map zoom level on open (~1,500 km across). */
private const val INITIAL_ZOOM = 6.0

/** Closest allowed zoom level (~50 km across); RainViewer's free tiles stop at 10. */
private const val MAX_ZOOM = 10.0

/** Farthest allowed zoom level (~continent-wide). */
private const val MIN_ZOOM = 3.0

/** Radar overlay opacity (0.7). */
private const val RADAR_ALPHA = 179

/**
 * The app's one radar tile cache (bounded by RadarTileStore.CAPACITY). It outlives each Radar card,
 * so scrolling the card off screen and back, or reopening the app, doesn't download the tiles again,
 * and a RainViewer 429 pause applies to every request the app makes.
 */
private val sharedTileStore by lazy { RadarTileStore(Http.client, decode = { BitmapFactory.decodeByteArray(it, 0, it.size) }) }

/** Web Mercator: longitude → 0…1. */
private fun mercX(lon: Double) = (lon + 180) / 360

/** Web Mercator: latitude → 0…1 from the top. */
private fun mercY(lat: Double): Double {
    val r = lat.coerceIn(-85.05112878, 85.05112878) * PI / 180
    return (1 - ln(tan(r) + 1 / cos(r)) / PI) / 2
}

/** 0…1 from the top → latitude. */
private fun latOf(y: Double) = atan(sinh(PI * (1 - 2 * y))) * 180 / PI

/**
 * Animates RainViewer's past frames over an osmdroid map — the Android counterpart of
 * RadarMapView.Coordinator: frames are shown only once their visible tiles are in (or have failed),
 * playback skips frames that aren't ready, and a banner appears if nothing is ready after a second.
 */
private class RadarController(val map: MapView) : Overlay() {
    /** Downloaded radar tiles, shared by every frame; handles RainViewer's 429 pauses. */
    val store = sharedTileStore

    /** The frame being drawn (its time is shown under the map), or null before one is ready. */
    var shownFrame by mutableStateOf<RainViewerClient.Frame?>(null)

    /** True once nothing has been ready for [BANNER_DELAY_MS]: shows "Waiting for radar data". */
    var waiting by mutableStateOf(false)

    /** Whether the animation is running (false: the newest ready frame stays up). */
    var playing = true

    /** RainViewer's tile host from the last frame list, or empty before one arrives. */
    private var host = ""

    /** The past frames, oldest first (usually 13, ten minutes apart). */
    private var frames: List<RainViewerClient.Frame> = emptyList()

    /** Index into [frames] of the frame drawn, or null when none is. */
    private var current: Int? = null

    /** When (uptime ms) the shown frame started missing tiles, or null when it has them all. */
    private var waitingSince: Long? = null

    /** Draws radar tiles at [RADAR_ALPHA] opacity, smoothed when scaled. */
    private val paint = Paint().apply { alpha = RADAR_ALPHA; isFilterBitmap = true }

    /** The map's current radar zoom. */
    private fun zoom() = map.zoomLevelDouble.roundToInt().coerceIn(0, 20)

    /** The visible area's tiles at [z], as (x, y). */
    private fun visibleTiles(z: Int): List<Pair<Int, Int>> {
        val box = map.boundingBox
        return RadarTiles.tiles(mercX(box.lonWest), mercY(box.latNorth), mercX(box.lonEast), mercY(box.latSouth), z)
    }

    /** @return frame [index]'s tile URL template. @param index 0 until frames.size. */
    private fun template(index: Int) = RainViewerClient.tileTemplate(host, frames[index])

    /** The source tiles frame [index] needs for the current view. */
    private fun needed(index: Int): List<RadarTileKey> {
        val z = zoom()
        val t = template(index)
        return visibleTiles(z).map { (x, y) -> RadarTiles.source(t, z, x, y).key }.distinct()
    }

    /** @return true when frame [index] has every tile for the current view loaded or failed. */
    private fun ready(index: Int) = store.isComplete(needed(index))

    /** Takes a new frame list (keeping the shown frame if it's still in it). */
    fun update(maps: RainViewerClient.Maps) {
        if (maps.host == host && maps.past.map { it.path } == frames.map { it.path }) return
        val shownPath = current?.let { frames[it].path }
        host = maps.host
        frames = maps.past
        current = shownPath?.let { p -> frames.indexOfFirst { it.path == p }.takeIf { it >= 0 } }
        prefetch()
        if (!playing || current == null) showNewestReady()
    }

    /** Requests every frame's tiles for the current view, newest first. */
    fun prefetch() {
        for (index in frames.indices.reversed()) for (key in needed(index)) store.fetch(key) { map.post { tileArrived() } }
    }

    /** A tile finished (main thread): shows the newest ready frame if paused or none shown, and redraws. */
    private fun tileArrived() {
        if (current == null || !playing) showNewestReady()
        map.invalidate()
        updateWaiting()
    }

    /** Shows the newest frame whose tiles are all in; does nothing if none is ready yet. */
    fun showNewestReady() {
        frames.indices.lastOrNull(::ready)?.let(::show)
    }

    /** Advances to the next ready frame. */
    fun step() {
        if (frames.isEmpty()) return
        val start = current ?: (frames.size - 1)
        for (offset in 1..frames.size) {
            val index = (start + offset) % frames.size
            if (ready(index)) return show(index)
        }
    }

    /** Draws frame [index] (0 until frames.size) and re-times the waiting banner. */
    private fun show(index: Int) {
        current = index
        shownFrame = frames[index]
        map.invalidate()
        updateWaiting()
    }

    /** Runs every second: retries missing tiles and times the waiting banner. */
    fun check() {
        val isWaiting = current?.let { !store.hasAll(needed(it)) } ?: true
        if (isWaiting) {
            prefetch()
            map.invalidate()
        }
        updateWaiting()
    }

    /** Shows the waiting banner once the shown frame has lacked tiles for [BANNER_DELAY_MS]; hides it once it hasn't. */
    private fun updateWaiting() {
        val isWaiting = current?.let { !store.hasAll(needed(it)) } ?: true
        if (!isWaiting) {
            waitingSince = null
            waiting = false
            return
        }
        val since = waitingSince ?: System.currentTimeMillis().also { waitingSince = it }
        if (System.currentTimeMillis() - since >= BANNER_DELAY_MS) waiting = true
    }

    override fun draw(canvas: Canvas, mapView: MapView, shadow: Boolean) {
        if (shadow) return
        val index = current ?: return
        val z = zoom()
        val t = template(index)
        val projection = mapView.projection
        val nw = Point()
        val se = Point()
        val n = (1 shl z).toDouble()
        for ((x, y) in visibleTiles(z)) {
            val source = RadarTiles.source(t, z, x, y)
            val image = store.image(source.key) ?: run {
                store.fetch(source.key) { map.post { tileArrived() } }
                null
            } ?: continue
            val cells = 1 shl source.shift
            val cw = image.width / cells
            val ch = image.height / cells
            if (cw <= 0 || ch <= 0) continue
            projection.toPixels(GeoPoint(latOf(y / n), x / n * 360 - 180), nw)
            projection.toPixels(GeoPoint(latOf((y + 1) / n), (x + 1) / n * 360 - 180), se)
            canvas.drawBitmap(
                image,
                Rect(source.subX * cw, source.subY * ch, (source.subX + 1) * cw, (source.subY + 1) * ch),
                Rect(nw.x, nw.y, se.x, se.y),
                paint,
            )
        }
    }
}

/**
 * The Radar card: an OpenStreetMap map centred on the station with RainViewer's last ~2 hours of
 * radar animating over it, a Play/Pause button, the shown frame's time, and both attributions.
 */
@SuppressLint("ClickableViewAccessibility")
@Composable
fun RadarCard(position: DevicePosition) {
    val context = LocalContext.current
    var maps by remember { mutableStateOf<RainViewerClient.Maps?>(null) }
    var failed by remember { mutableStateOf(false) }
    var playing by remember { mutableStateOf(true) }
    // Keyed on the position: a different station (after Change Device) gets a map centred on it.
    val controller = remember(position) {
        Configuration.getInstance().apply {
            userAgentValue = "${BuildConfig.APPLICATION_ID}/${BuildConfig.VERSION_NAME}"
            osmdroidBasePath = File(context.cacheDir, "osmdroid")
            osmdroidTileCache = File(context.cacheDir, "osmdroid/tiles")
        }
        val map = MapView(context).apply {
            setTileSource(TileSourceFactory.MAPNIK)
            setMultiTouchControls(true)
            zoomController.setVisibility(org.osmdroid.views.CustomZoomButtonsController.Visibility.NEVER)
            minZoomLevel = MIN_ZOOM
            maxZoomLevel = MAX_ZOOM
            controller.setZoom(INITIAL_ZOOM)
            controller.setCenter(GeoPoint(position.latitude, position.longitude))
            setOnTouchListener { v, _ -> v.parent?.requestDisallowInterceptTouchEvent(true); false }
        }
        RadarController(map).also { c ->
            map.overlays.add(c)
            map.overlays.add(Marker(map).apply {
                this.position = GeoPoint(position.latitude, position.longitude)
                title = context.getString(R.string.station)
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_BOTTOM)
                icon = androidx.core.content.ContextCompat.getDrawable(context, R.drawable.ic_station_marker)
                infoWindow = null
            })
            map.overlays.add(CopyrightOverlay(context))
            map.addMapListener(object : org.osmdroid.events.MapListener {
                override fun onScroll(event: org.osmdroid.events.ScrollEvent?): Boolean { c.prefetch(); return false }
                override fun onZoom(event: org.osmdroid.events.ZoomEvent?): Boolean { c.prefetch(); return false }
            })
        }
    }
    // Everything below follows the activity: the map pauses and the RainViewer reload, frame
    // animation and tile checks stop while the app is in the background (not just when the card
    // scrolls away), so a stopped app in Recents makes no requests.
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, controller) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> controller.map.onResume()
                Lifecycle.Event.ON_PAUSE -> controller.map.onPause()
                else -> Unit
            }
        }
        lifecycle.addObserver(observer) // replays ON_RESUME at once if the activity is already resumed
        onDispose {
            lifecycle.removeObserver(observer)
            controller.map.onPause()
            controller.map.onDetach()
        }
    }
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { while (true) {
            try {
                val loaded = RainViewerClient().fetchMaps()
                if (loaded.past.isNotEmpty()) {
                    maps = loaded
                    failed = false
                } else if (maps == null) failed = true
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                logWarning("RainViewer maps fetch failed: $e")
                if (maps == null) failed = true
            }
            delay(RELOAD_MS)
        } }
    }
    LaunchedEffect(maps, controller) { maps?.let(controller::update) }
    LaunchedEffect(playing, lifecycle, controller) {
        controller.playing = playing
        if (!playing) controller.showNewestReady()
        if (playing) lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                delay(FRAME_INTERVAL_MS)
                controller.step()
            }
        }
    }
    LaunchedEffect(lifecycle, controller) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { while (true) { delay(1_000); controller.check() } }
    }

    StationCard(stringResource(R.string.radar)) {
        if (failed) {
            Caption(stringResource(R.string.radar_unavailable))
            return@StationCard
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedButton({ playing = !playing }) { Text(stringResource(if (playing) R.string.pause else R.string.play)) }
            Spacer(Modifier.weight(1f))
            controller.shownFrame?.let { Caption(Format.time(Instant.ofEpochSecond(it.time))) }
        }
        Box(Modifier.fillMaxWidth().height(300.dp).clip(RoundedCornerShape(10.dp))) {
            // key: AndroidView calls its factory once, so a new controller (new station) needs a new view.
            key(controller) { AndroidView({ controller.map }, Modifier.fillMaxWidth().height(300.dp)) }
            androidx.compose.animation.AnimatedVisibility(controller.waiting, Modifier.align(Alignment.TopCenter).padding(8.dp), enter = fadeIn(), exit = fadeOut()) {
                Surface(shape = RoundedCornerShape(50), tonalElevation = 3.dp, shadowElevation = 2.dp) {
                    Row(Modifier.padding(horizontal = 10.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp)
                        Text(stringResource(R.string.radar_waiting), style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }
        TextButton({ openUrl(context, "https://www.rainviewer.com/") }) {
            Text(stringResource(R.string.weather_data_by_rainviewer), style = MaterialTheme.typography.labelSmall)
        }
    }
}

