package org.davemercer.sensecapweather.ui

import okhttp3.OkHttpClient
import org.davemercer.sensecapweather.networking.MockServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Ports of ios/SenseCAP_WeatherTests/Views/RadarTilesTests.swift and RadarTileStoreTests.swift. */
class RadarTilesTest {
    @Test fun sourceUpscalesPastMaxZoom() {
        val deep = RadarTiles.source("t", 9, 83, 182)
        assertEquals(RadarTileKey("t", 7, 20, 45), deep.key)
        assertEquals(2, deep.shift)
        assertEquals(3, deep.subX)
        assertEquals(2, deep.subY)
        val shallow = RadarTiles.source("t", 6, 10, 22)
        assertEquals(RadarTileKey("t", 6, 10, 22), shallow.key)
        assertEquals(0, shallow.shift)
    }

    @Test fun tilesInRect() {
        val size = 1.0 / 64
        assertEquals(listOf(10 to 22), RadarTiles.tiles(10 * size, 22 * size, 11 * size, 23 * size, 6))
        assertEquals(4, RadarTiles.tiles(0.0, 0.0, 1.0, 1.0, 1).size)
    }

    @Test fun keyURL() =
        assertEquals("https://h/p/256/7/20/45/2/1_1.png", RadarTileKey("https://h/p/256/{z}/{x}/{y}/2/1_1.png", 7, 20, 45).url)

    @Test fun retryAfterParsing() {
        assertEquals(120L, RadarTileStore.retryAfter("120"))
        assertEquals(RadarTileStore.RATE_LIMIT_PAUSE_SECONDS, RadarTileStore.retryAfter(null))
        assertEquals(RadarTileStore.RATE_LIMIT_PAUSE_SECONDS, RadarTileStore.retryAfter("0"))
        assertEquals(RadarTileStore.RATE_LIMIT_PAUSE_SECONDS, RadarTileStore.retryAfter("soon"))
    }
}

class RadarTileStoreTest {
    private val mock = MockServer()
    private var time: Instant = Instant.ofEpochSecond(1_000_000)
    private val store = RadarTileStore(OkHttpClient(), now = { time }, decode = { it })
    private val tileA get() = RadarTileKey("${mock.base}/a/{z}/{x}/{y}.png", 6, 1, 2)
    private val tileB get() = RadarTileKey("${mock.base}/b/{z}/{x}/{y}.png", 6, 1, 2)

    @After fun tearDown() = mock.close()

    private fun serve(status: Int, retryAfter: String? = null) {
        mock.server.dispatcher = object : mockwebserver3.Dispatcher() {
            override fun dispatch(request: mockwebserver3.RecordedRequest): mockwebserver3.MockResponse {
                mock.requests.add(request)
                return mockwebserver3.MockResponse.Builder().code(status).body("png").apply {
                    retryAfter?.let { addHeader("Retry-After", it) }
                }.build()
            }
        }
    }

    private fun fetchAndWait(key: RadarTileKey) {
        val done = CountDownLatch(1)
        store.fetch(key) { done.countDown() }
        assertTrue("fetch ended", done.await(5, TimeUnit.SECONDS))
    }

    private fun assertNotFetched(key: RadarTileKey) {
        val before = mock.requests.size
        val done = CountDownLatch(1)
        store.fetch(key) { done.countDown() }
        assertFalse("fetch should not run", done.await(300, TimeUnit.MILLISECONDS))
        assertEquals(before, mock.requests.size)
    }

    @Test fun loadedTileIsCached() {
        serve(200)
        fetchAndWait(tileA)
        assertTrue(store.hasAll(listOf(tileA)))
        assertTrue(store.isComplete(listOf(tileA)))
        assertNotFetched(tileA)
    }

    @Test fun failedTileWaitsBeforeRetry() {
        serve(500)
        fetchAndWait(tileA)
        assertEquals(1, mock.requests.size)
        assertNotFetched(tileA)
        time = time.plusSeconds(RadarTileStore.RETRY_DELAY_SECONDS - 1)
        assertNotFetched(tileA)
        time = time.plusSeconds(2)
        fetchAndWait(tileA)
        assertEquals(2, mock.requests.size)
    }

    @Test fun frameWithOnlyFailedTilesIsNotComplete() {
        serve(500)
        fetchAndWait(tileA)
        assertFalse(store.isComplete(listOf(tileA)))
        assertFalse(store.hasAll(listOf(tileA)))
        assertTrue(store.hasAll(emptyList()))
    }

    @Test fun rateLimitPausesAllFetchesForRetryAfter() {
        serve(429, "120")
        fetchAndWait(tileA)
        assertNotFetched(tileB)
        time = time.plusSeconds(119)
        assertNotFetched(tileB)
        time = time.plusSeconds(2)
        fetchAndWait(tileB)
        assertEquals(2, mock.requests.size)
    }

    @Test fun rateLimitWithoutRetryAfterUsesDefaultPause() {
        serve(429)
        fetchAndWait(tileA)
        time = time.plusSeconds(RadarTileStore.RATE_LIMIT_PAUSE_SECONDS - 1)
        assertNotFetched(tileB)
        time = time.plusSeconds(2)
        fetchAndWait(tileB)
        assertEquals(2, mock.requests.size)
    }
}
