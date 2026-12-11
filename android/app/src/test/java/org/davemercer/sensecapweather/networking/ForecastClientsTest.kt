package org.davemercer.sensecapweather.networking

import kotlinx.coroutines.test.runTest
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.models.HistoryRange
import org.davemercer.sensecapweather.models.NWSAlertSeverity
import org.davemercer.sensecapweather.models.WeatherIconKey
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/**
 * Ports of ios/SenseCAP_WeatherTests/Networking/{AirQualityClient,NWSClient,NWSAlertsClient,
 * OpenMeteoForecastClient,ForecastService}Tests.swift.
 */
class ForecastClientsTest {
    private val mock = MockServer()

    @After fun tearDown() = mock.close()

    private val airQuality get() = AirQualityClient(baseUrl = "${mock.base}/v1/air-quality")
    private val nws get() = NWSClient(baseUrl = mock.base)
    private val alerts get() = NWSAlertsClient(baseUrl = mock.base)
    private val openMeteo get() = OpenMeteoForecastClient(baseUrl = "${mock.base}/v1/forecast")
    private val service get() = ForecastService(NWSClient(baseUrl = "${mock.base}/nws"), OpenMeteoForecastClient(baseUrl = "${mock.base}/om"))

    private fun pointsBody(prefix: String = "") =
        """{"properties": {"forecast": "${mock.base}$prefix/gridpoints/X/1,2/forecast", "forecastHourly": "${mock.base}$prefix/gridpoints/X/1,2/forecast/hourly"}}"""

    // AirQualityClient

    @Test fun fetchCurrentParsesReading() = runTest {
        mock.respond { 200 to """{"current": {"us_aqi": 42, "pm2_5": 5.5, "pm10": 10.1, "time": "2024-01-01T00:00"}}""" }
        val reading = airQuality.fetchCurrent(0.0, 0.0)
        assertEquals(42, reading.aqi)
        assertEquals(5.5, reading.pm2_5!!, 0.0)
        assertEquals(10.1, reading.pm10!!, 0.0)
        assertEquals(Instant.parse("2024-01-01T00:00:00Z"), reading.time)
    }

    @Test fun fetchCurrentMalformedResponseThrows() = runTest {
        mock.respond { 200 to """{"current": {}}""" }
        try {
            airQuality.fetchCurrent(0.0, 0.0); fail()
        } catch (_: ServiceException.Malformed) {
        }
    }

    @Test fun fetchCurrentHTTPErrorThrows() = runTest {
        mock.respond { 500 to "" }
        try {
            airQuality.fetchCurrent(0.0, 0.0); fail()
        } catch (e: ServiceException.Http) {
            assertEquals(500, e.code)
        }
    }

    @Test fun fetchForecastBucketsHourlyAndDaily() = runTest {
        mock.respond { 200 to """{"hourly": {"time": ["2024-01-01T05:00", "2024-01-01T10:00"], "us_aqi": [30, 60]}}""" }
        val forecast = airQuality.fetchForecast(0.0, 0.0, ZoneOffset.UTC)
        assertEquals(2, forecast.hourly.size)
        assertEquals(60, forecast.daily["2024-01-01"])
    }

    @Test fun fetchHistoryFiltersToWindow() = runTest {
        val format = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm").withZone(ZoneOffset.UTC)
        val now = Instant.now()
        val inWindow = format.format(now.minusSeconds(3600))
        val outOfWindow = format.format(now.minusSeconds(10 * 24 * 3600))
        mock.respond { 200 to """{"hourly": {"time": ["$outOfWindow", "$inWindow"], "us_aqi": [10, 20]}}""" }
        val points = airQuality.fetchHistory(0.0, 0.0, HistoryRange.DAY)
        assertEquals(listOf(20.0), points.map { it.value })
    }

    // NWSClient

    @Test fun fetchHourlyParsesPeriodsAndTruncates() = runTest {
        val periods = (0 until 30).joinToString(",") { hour ->
            """{"startTime": "2024-01-01T${"%02d".format(hour)}:00:00+00:00", "temperature": 50, "temperatureUnit": "F",
               "shortForecast": "Sunny", "isDaytime": true, "probabilityOfPrecipitation": {"value": 10},
               "windSpeed": "10 mph", "windDirection": "NW", "windGust": "20 mph"}"""
        }
        mock.respond { r -> 200 to if (r.url.encodedPath.contains("/points/")) pointsBody() else """{"properties": {"periods": [$periods]}}""" }
        val result = nws.fetchHourly(47.6, -122.3, 24)
        assertEquals(24, result.size)
        assertEquals(WeatherIconKey.SUN, result[0].iconKey)
        assertEquals(10, result[0].pop)
        assertEquals("10 mph", result[0].windSpeed)
        assertEquals("NW", result[0].windDirection)
        assertEquals("20 mph", result[0].windGust)
        assertEquals(2, mock.requests.size)
        assertEquals("/points/47.6,-122.3", mock.requests[0].url.encodedPath)
    }

    @Test fun fetchDailyPairsDayAndNightPeriods() = runTest {
        val periods = """[
            {"startTime": "2024-01-01T06:00:00+00:00", "temperature": 70, "temperatureUnit": "F", "shortForecast": "Sunny", "isDaytime": true,
             "windSpeed": "10 mph", "windDirection": "NW", "windGust": "20 mph"},
            {"startTime": "2024-01-01T18:00:00+00:00", "temperature": 50, "temperatureUnit": "F", "shortForecast": "Clear", "isDaytime": false,
             "windSpeed": "5 mph", "windDirection": "N"}]"""
        mock.respond { r -> 200 to if (r.url.encodedPath.contains("/points/")) pointsBody() else """{"properties": {"periods": $periods}}""" }
        val day = nws.fetchDaily(47.6, -122.3, 7).single()
        assertEquals(70, day.high)
        assertEquals(50, day.low)
        assertEquals("10 mph", day.windSpeed)
        assertEquals("NW", day.windDirection)
        assertEquals("20 mph", day.windGust)
    }

    @Test fun missingGridURLsThrowsNoForecastForLocation() = runTest {
        mock.respond { 200 to """{"properties": {}}""" }
        try {
            nws.fetchHourly(0.0, 0.0); fail()
        } catch (_: ServiceException.NoForecastForLocation) {
        }
    }

    @Test fun nwsHTTPErrorStatusThrows() = runTest {
        mock.respond { 503 to "" }
        try {
            nws.fetchHourly(0.0, 0.0); fail()
        } catch (e: ServiceException.Http) {
            assertEquals(503, e.code)
        }
    }

    @Test fun requestIncludesAndroidUserAgent() = runTest {
        mock.respond { 200 to pointsBody() }
        runCatching { nws.fetchHourly(0.0, 0.0) }
        assertEquals(NWS_USER_AGENT, mock.requests[0].headers["User-Agent"])
        assertTrue(NWS_USER_AGENT.startsWith("SenseCAPWeather-Android/"))
    }

    // NWSAlertsClient

    @Test fun alertsURLRoundsToFourPlaces() =
        assertEquals(
            "https://api.weather.gov/alerts/active?point=47.1235,-122.9877&status=actual",
            NWSAlertsClient().alertsURL(47.123456, -122.987654),
        )

    @Test fun alertsURLTrimsTrailingZeros() =
        assertEquals("https://api.weather.gov/alerts/active?point=47.5,-122&status=actual", NWSAlertsClient().alertsURL(47.5, -122.0))

    @Test fun fetchActiveParsesAlertsAndSendsHeaders() = runTest {
        mock.respond {
            200 to """{"features": [{"properties": {"event": "Wind Advisory", "headline": "h", "severity": "Severe", "ends": "2099-01-01T00:00:00+00:00"}}]}"""
        }
        val result = alerts.fetchActive(47.6, -122.3)
        assertEquals(listOf("Wind Advisory"), result.map { it.event })
        assertEquals(NWSAlertSeverity.SEVERE, result[0].severity)
        assertEquals(NWS_USER_AGENT, mock.requests[0].headers["User-Agent"])
        assertEquals("application/geo+json", mock.requests[0].headers["Accept"])
    }

    @Test fun outOfCoverageReturnsNoAlerts() = runTest {
        mock.respond { 400 to """{"detail": "out of bounds"}""" }
        assertTrue(alerts.fetchActive(51.5, -0.1).isEmpty())
    }

    @Test fun alertsServerErrorThrows() = runTest {
        mock.respond { 503 to "" }
        try {
            alerts.fetchActive(47.6, -122.3); fail()
        } catch (e: ServiceException.Http) {
            assertEquals(503, e.code)
        }
    }

    // OpenMeteoForecastClient

    @Test fun openMeteoHourlyParsesWMOCodesAndTruncates() = runTest {
        mock.respond {
            200 to """{"hourly": {"time": ["2024-01-01T00:00", "2024-01-01T01:00"], "temperature_2m": [50, 52],
                "weather_code": [0, 61], "is_day": [1, 0], "precipitation_probability": [0, 40]}}"""
        }
        val periods = openMeteo.fetchHourly(0.0, 0.0, 1)
        assertEquals(1, periods.size)
        assertEquals(WeatherIconKey.SUN, periods[0].iconKey)
        assertEquals(50, periods[0].temperature)
    }

    @Test fun openMeteoDailyParsesHighLowAndCode() = runTest {
        mock.respond { 200 to """{"daily": {"time": ["2024-01-01"], "temperature_2m_max": [75], "temperature_2m_min": [55], "weather_code": [61]}}""" }
        val day = openMeteo.fetchDaily(0.0, 0.0, 7).single()
        assertEquals(75, day.high)
        assertEquals(55, day.low)
        assertEquals(WeatherIconKey.RAIN, day.iconKey)
        assertEquals(R.string.condition_rain, day.shortForecastRes)
        assertEquals(Instant.parse("2024-01-01T12:00:00Z"), day.date)
    }

    @Test fun openMeteoWindAndGustAboveThreshold() = runTest {
        mock.respond {
            200 to """{"hourly": {"time": ["2024-01-01T00:00"], "temperature_2m": [50], "weather_code": [0], "is_day": [1],
                "wind_speed_10m": [10], "wind_gusts_10m": [25], "wind_direction_10m": [315]}}"""
        }
        val p = openMeteo.fetchHourly(0.0, 0.0, 1)[0]
        assertEquals("10 mph", p.windSpeed)
        assertEquals("NW", p.windDirection)
        assertEquals("25 mph", p.windGust)
    }

    @Test fun openMeteoOmitsGustBelowThreshold() = runTest {
        mock.respond {
            200 to """{"hourly": {"time": ["2024-01-01T00:00"], "temperature_2m": [50], "weather_code": [0], "is_day": [1],
                "wind_speed_10m": [10], "wind_gusts_10m": [14], "wind_direction_10m": [315]}}"""
        }
        assertNull(openMeteo.fetchHourly(0.0, 0.0, 1)[0].windGust)
    }

    @Test fun openMeteoDailyParsesWind() = runTest {
        mock.respond {
            200 to """{"daily": {"time": ["2024-01-01"], "temperature_2m_max": [75], "temperature_2m_min": [55], "weather_code": [61],
                "wind_speed_10m_max": [12], "wind_gusts_10m_max": [30], "wind_direction_10m_dominant": [180]}}"""
        }
        val day = openMeteo.fetchDaily(0.0, 0.0, 7)[0]
        assertEquals("12 mph", day.windSpeed)
        assertEquals("S", day.windDirection)
        assertEquals("30 mph", day.windGust)
    }

    @Test fun openMeteoMalformedResponseThrows() = runTest {
        mock.respond { 200 to "not json" }
        try {
            openMeteo.fetchHourly(0.0, 0.0); fail()
        } catch (_: ServiceException.Malformed) {
        }
    }

    @Test fun openMeteoMismatchedArrayLengthsAreTolerated() = runTest {
        mock.respond {
            200 to """{"hourly": {"time": ["2024-01-01T00:00", "2024-01-01T01:00"], "temperature_2m": [50, 52], "weather_code": [61], "is_day": [1, 1]}}"""
        }
        val periods = openMeteo.fetchHourly(0.0, 0.0, 2)
        assertEquals(2, periods.size)
        assertEquals(WeatherIconKey.SUN, periods[1].iconKey)
    }

    // ForecastService

    @Test fun usesNWSWhenItSucceeds() = runTest {
        mock.respond { r ->
            200 to when {
                r.url.encodedPath.contains("/points/") -> pointsBody("/nws")
                else -> """{"properties": {"periods": [{"startTime": "2024-01-01T00:00:00+00:00", "temperature": 70, "temperatureUnit": "F", "shortForecast": "Sunny", "isDaytime": true}]}}"""
            }
        }
        assertEquals(70, service.fetchHourly(47.6, -122.3, 1).single().temperature)
    }

    @Test fun fallsBackToOpenMeteoWhenNWSFails() = runTest {
        mock.respond { r ->
            if (r.url.encodedPath.startsWith("/nws")) 503 to ""
            else 200 to """{"hourly": {"time": ["2024-01-01T00:00"], "temperature_2m": [55], "weather_code": [3], "is_day": [1]}}"""
        }
        val p = service.fetchHourly(47.6, -122.3, 1).single()
        assertEquals(55, p.temperature)
        assertEquals("F", p.unit)
    }

    @Test fun fallsBackForDailyForecastToo() = runTest {
        mock.respond { r ->
            if (r.url.encodedPath.startsWith("/nws")) 503 to ""
            else 200 to """{"daily": {"time": ["2024-01-01"], "temperature_2m_max": [80], "temperature_2m_min": [60], "weather_code": [0]}}"""
        }
        assertEquals(80, service.fetchDaily(47.6, -122.3, 1).single().high)
    }
}
