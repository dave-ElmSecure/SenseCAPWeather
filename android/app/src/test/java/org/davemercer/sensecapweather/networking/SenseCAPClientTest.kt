package org.davemercer.sensecapweather.networking

import kotlinx.coroutines.test.runTest
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import org.davemercer.sensecapweather.models.Credentials
import org.davemercer.sensecapweather.models.HistoryRange
import org.davemercer.sensecapweather.models.ValueRange
import org.davemercer.sensecapweather.models.ValueTrend
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.util.Collections

/**
 * Port of ios/SenseCAP_WeatherTests/Networking/SenseCAPClientTests.swift and SenseCAPModelsTests.swift,
 * using OkHttp's MockWebServer in place of the iOS MockURLProtocol.
 */
class SenseCAPClientTest {
    private lateinit var server: MockWebServer
    private lateinit var client: SenseCAPClient
    private val requests = Collections.synchronizedList(mutableListOf<RecordedRequest>())

    @Before fun setUp() {
        server = MockWebServer()
        server.start()
        client = SenseCAPClient(Credentials("EUI123", "id", "key"), baseUrl = server.url("/openapi").toString())
    }

    @After fun tearDown() = server.close()

    /** Answers every request with [handler]'s (status, body), recording each request. */
    private fun respond(handler: (RecordedRequest) -> Pair<Int, String>) {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requests.add(request)
                val (code, body) = handler(request)
                return MockResponse.Builder().code(code).body(body).build()
            }
        }
    }

    private fun RecordedRequest.isHistory() = url.encodedPath.endsWith("list_telemetry_data")

    @Test fun fetchLatestReadingsParsesAndSortsReadings() = runTest {
        respond {
            200 to """{"code": "0", "data": [
                {"points": [{"measurement_value": 5, "measurement_id": "4105", "time": "2024-01-01T00:00:00.000Z"}]},
                {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "2024-01-01T00:00:00.000Z"}]}
            ]}"""
        }
        val readings = client.fetchLatestReadings()
        assertEquals(listOf("4097", "4105"), readings.map { it.measurementID })
        assertEquals(20.0, readings[0].value, 0.0)
    }

    @Test fun fetchLatestReadingsRequestIncludesBasicAuthAndDeviceEUI() = runTest {
        respond { 200 to """{"code": "0", "data": []}""" }
        client.fetchLatestReadings()
        val request = requests.single()
        assertEquals("EUI123", request.url.queryParameter("device_eui"))
        assertEquals("Basic aWQ6a2V5", request.headers["Authorization"])
    }

    @Test fun appLevelErrorThrows() = runTest {
        respond { 200 to """{"code": "11", "msg": "bad key"}""" }
        try {
            client.fetchLatestReadings()
            fail("expected an error")
        } catch (e: SenseCAPException.Api) {
            assertEquals("bad key", e.message)
        }
    }

    @Test fun fetchLatestReadingsReplacesRainAccumulationWithRollingTotal() = runTest {
        respond { request ->
            200 to if (request.isHistory()) {
                """{"code": "0", "data": {"list": [[[0, "4213"]],
                   [[[100, "2024-01-01T00:00:00.000Z"], [102.5, "2024-01-01T00:01:00.000Z"], [105, "2024-01-01T00:02:00.000Z"]]]]}}"""
            } else {
                """{"code": "0", "data": [{"points": [{"measurement_value": 999, "measurement_id": "4213", "time": "2024-01-01T00:05:00.000Z"}]}]}"""
            }
        }
        val readings = client.fetchLatestReadings()
        assertEquals(1, readings.size)
        assertEquals(5.0, readings[0].value, 0.0)
    }

    @Test fun fetchLatestReadingsOmitsRainAccumulationWhenHistoryFetchFails() = runTest {
        respond { request ->
            if (request.isHistory()) 500 to "" else 200 to """{"code": "0", "data": [
                {"points": [{"measurement_value": 999, "measurement_id": "4213", "time": "t"}]},
                {"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "t"}]}]}"""
        }
        assertEquals(listOf("4097"), client.fetchLatestReadings().map { it.measurementID })
    }

    @Test fun fetchLatestReadingsSkipsHistoryFetchWhenNoRainAccumulationPresent() = runTest {
        respond { 200 to """{"code": "0", "data": [{"points": [{"measurement_value": 20, "measurement_id": "4097", "time": "t"}]}]}""" }
        client.fetchLatestReadings()
        assertEquals(1, requests.size)
    }

    @Test fun nullMeasurementValueIsSkipped() = runTest {
        respond { 200 to """{"code": "0", "data": [{"points": [{"measurement_value": null, "measurement_id": "4097", "time": "t"}]}]}""" }
        assertTrue(client.fetchLatestReadings().isEmpty())
    }

    @Test fun fetchLatestReadingsHTTPErrorStatus() = runTest {
        respond { 500 to "" }
        try {
            client.fetchLatestReadings()
            fail("expected an error")
        } catch (e: SenseCAPException.Http) {
            assertEquals(500, e.code)
        }
    }

    @Test fun fetchLatestReadingsMalformedJSONThrowsDecodingError() = runTest {
        respond { 200 to "not json" }
        try {
            client.fetchLatestReadings()
            fail("expected an error")
        } catch (_: SenseCAPException.Decoding) {
        }
    }

    @Test fun fetchDeviceInfoParsesPositionAndName() = runTest {
        respond { 200 to """{"code": "0", "data": [{"position": {"latitude": 47.6, "longitude": -122.3}, "device_name": "Backyard"}]}""" }
        val info = client.fetchDeviceInfo()
        assertEquals(47.6, info.position.latitude, 0.0)
        assertEquals(-122.3, info.position.longitude, 0.0)
        assertEquals("Backyard", info.name)
    }

    @Test fun fetchDeviceInfoRequestIsPOSTWithJSONBody() = runTest {
        respond { 200 to """{"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}}]}""" }
        client.fetchDeviceInfo()
        val request = requests.single()
        assertEquals("POST", request.method)
        assertTrue(request.headers["Content-Type"]!!.startsWith("application/json"))
        assertEquals("""{"device_euis":["EUI123"]}""", request.body!!.utf8())
    }

    @Test fun fetchDeviceInfoMissingNameIsNull() = runTest {
        respond { 200 to """{"code": "0", "data": [{"position": {"latitude": 1, "longitude": 2}, "device_name": "  "}]}""" }
        assertNull(client.fetchDeviceInfo().name)
    }

    @Test fun missingPositionIsNoPositionError() = runTest {
        respond { 200 to """{"code": "0", "data": [{}]}""" }
        try {
            client.fetchDeviceInfo()
            fail("expected an error")
        } catch (_: SenseCAPException.NoPosition) {
        }
    }

    @Test fun fetchHistoryParsesHeterogeneousShapeAndSortsAscending() = runTest {
        respond {
            200 to """{"code": "0", "data": {"list": [[[0, "4097"]],
                [[[10, "2024-01-01T00:02:00.000Z"], [0, "2024-01-01T00:00:00.000Z"]]]]}}"""
        }
        val points = client.fetchHistory("4097", HistoryRange.DAY)
        assertEquals(listOf(0.0, 10.0), points.map { it.value })
    }

    @Test fun fetchHistoryScalesLimitByLeadIn() = runTest {
        respond { 200 to """{"code": "0", "data": {}}""" }
        client.fetchHistory("4213", HistoryRange.DAY, leadInSeconds = 24 * 3600)
        assertEquals("1200", requests.single().url.queryParameter("limit"))
    }

    @Test fun fetchWindRoseRequestsBothMeasurementsAndBins() = runTest {
        respond { request ->
            val id = request.url.queryParameter("measurement_id")
            val value = if (id == "4104") 180 else 5
            200 to """{"code": "0", "data": {"list": [[[1, "$id"]], [[[$value, "2024-01-01T00:00:00.000Z"]]]]}}"""
        }
        val rose = client.fetchWindRose(HistoryRange.MONTH)
        assertEquals(setOf("4104", "4105"), requests.map { it.url.queryParameter("measurement_id") }.toSet())
        assertEquals(listOf("12000", "12000"), requests.map { it.url.queryParameter("limit") })
        val first = requests[0].url
        val span = (first.queryParameter("time_end")!!.toLong() - first.queryParameter("time_start")!!.toLong()) / 1000
        assertEquals(30.0 * 86400, span.toDouble(), 1.0)
        assertEquals(1, rose.total)
        assertEquals(8, rose.prevailingSector)
    }

    @Test fun fetchHistoryEmptyListReturnsEmpty() = runTest {
        respond { 200 to """{"code": "0", "data": {}}""" }
        assertTrue(client.fetchHistory("4097", HistoryRange.DAY).isEmpty())
    }

    @Test fun parseExtremesComputesPerMeasurementRanges() {
        val body = """{"code": "0", "data": {"list": [
            [[1, "4097"], [1, "4104"], [1, "4213"], [1, "4101"], [2, "4097"]],
            [
                [[20.5, "2024-01-01T00:00:00.000Z"], [18.0, "2024-01-01T00:05:00.000Z"], [22.0, "2024-01-01T00:10:00.000Z"]],
                [[3, "2024-01-01T00:00:00.000Z"], [358, "2024-01-01T00:05:00.000Z"]],
                [[100, "2024-01-01T00:00:00.000Z"], [105, "2024-01-01T00:05:00.000Z"]],
                [[101325, "2024-01-01T00:00:00.000Z"]],
                [[25.0, "2024-01-01T00:00:00.000Z"]]
            ]]}}"""
        val extremes = SenseCAPClient.parseDailySummary(body).extremes
        assertEquals(ValueRange(18.0, 25.0), extremes["4097"])
        assertEquals(ValueRange(101325.0, 101325.0), extremes["4101"])
        assertNull(extremes["4104"])
        assertNull(extremes["4213"])
        assertEquals(2, extremes.size)
    }

    @Test(expected = SenseCAPException.Api::class)
    fun parseExtremesApiErrorThrows() {
        SenseCAPClient.parseDailySummary("""{"code": "11", "msg": "bad key"}""")
    }

    @Test fun parseDailySummaryComputesTrends() {
        val json = """{"code":"0","data":{"list":[
          [[1,"4097"],[1,"4101"],[1,"4098"]],
          [[[18.0,"2026-01-01T09:00:00.000Z"],[19.0,"2026-01-01T10:30:00.000Z"],[21.5,"2026-01-01T12:00:00.000Z"]],
           [[101500,"2026-01-01T12:00:00.000Z"]],
           [[50,"2026-01-01T09:00:00.000Z"],[60,"2026-01-01T12:00:00.000Z"]]]
        ]}}"""
        val summary = SenseCAPClient.parseDailySummary(json)
        assertEquals(mapOf("4097" to ValueTrend(18.0, 21.5)), summary.trends)
        assertEquals(ValueRange(50.0, 60.0), summary.extremes["4098"])
    }

    @Test fun parseSeriesAcceptsTimesWithoutFractionalSeconds() {
        val json = """{"code":"0","data":{"list":[[[1,"4097"]],[[[2,"2026-01-01T09:00:00Z"],[1,"2026-01-01T08:00:00.000Z"]]]]}}"""
        assertEquals(listOf(1.0, 2.0), SenseCAPClient.parseSeries(json)["4097"]!!.map { it.value })
    }

    /** iOS's ISO8601DateFormatter accepts a numeric offset as well as "Z"; so must we. */
    @Test fun parseInstantAcceptsAnOffset() {
        assertEquals(java.time.Instant.parse("2026-12-11T16:00:00Z"), SenseCAPClient.parseInstant("2026-12-11T08:00:00-08:00"))
        assertEquals(java.time.Instant.parse("2026-12-11T16:00:00.500Z"), SenseCAPClient.parseInstant("2026-12-11T17:00:00.500+01:00"))
        assertEquals(null, SenseCAPClient.parseInstant("not a time"))
    }
}
