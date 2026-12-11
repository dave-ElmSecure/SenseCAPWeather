package org.davemercer.sensecapweather.models

import org.davemercer.sensecapweather.formatting.SpeedUnit
import org.davemercer.sensecapweather.formatting.TemperatureUnit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Port of ios/SenseCAP_WeatherTests/Models/ForecastTests.swift. */
class ForecastTest {
    @Test fun conditionKeywords() {
        assertEquals(WeatherIconKey.STORM, WeatherIconKey.forCondition("Thunderstorms likely", true))
        assertEquals(WeatherIconKey.SNOW, WeatherIconKey.forCondition("Snow showers", true))
        assertEquals(WeatherIconKey.RAIN, WeatherIconKey.forCondition("Light rain", true))
        assertEquals(WeatherIconKey.FOG, WeatherIconKey.forCondition("Patchy fog", true))
        assertEquals(WeatherIconKey.CLOUD, WeatherIconKey.forCondition("Cloudy", true))
        assertEquals(WeatherIconKey.CLOUD_MOON, WeatherIconKey.forCondition("Cloudy", false))
        assertEquals(WeatherIconKey.CLOUD, WeatherIconKey.forCondition("Partly Cloudy", true))
        assertEquals(WeatherIconKey.CLOUD_SUN, WeatherIconKey.forCondition("Partly Sunny", true))
        assertEquals(WeatherIconKey.CLOUD_MOON, WeatherIconKey.forCondition("Mostly Clear", false))
        assertEquals(WeatherIconKey.SUN, WeatherIconKey.forCondition("Sunny", true))
        assertEquals(WeatherIconKey.MOON, WeatherIconKey.forCondition("Clear", false))
    }

    @Test fun wmoCodes() {
        assertEquals(WeatherIconKey.STORM, WeatherIconKey.forWMOCode(95, true))
        assertEquals(WeatherIconKey.STORM, WeatherIconKey.forWMOCode(99, true))
        assertEquals(WeatherIconKey.SNOW, WeatherIconKey.forWMOCode(71, true))
        assertEquals(WeatherIconKey.RAIN, WeatherIconKey.forWMOCode(61, true))
        assertEquals(WeatherIconKey.FOG, WeatherIconKey.forWMOCode(45, true))
        assertEquals(WeatherIconKey.CLOUD, WeatherIconKey.forWMOCode(3, true))
        assertEquals(WeatherIconKey.CLOUD_MOON, WeatherIconKey.forWMOCode(3, false))
        assertEquals(WeatherIconKey.CLOUD_SUN, WeatherIconKey.forWMOCode(2, true))
        assertEquals(WeatherIconKey.CLOUD_MOON, WeatherIconKey.forWMOCode(2, false))
        assertEquals(WeatherIconKey.SUN, WeatherIconKey.forWMOCode(0, true))
        assertEquals(WeatherIconKey.MOON, WeatherIconKey.forWMOCode(0, false))
        assertEquals(WeatherIconKey.SUN, WeatherIconKey.forWMOCode(12345, true))
    }

    @Test fun temperatureConversion() {
        assertEquals(68, ForecastUnitConversion.convertTemperature(68, "F", TemperatureUnit.FAHRENHEIT))
        assertEquals(20, ForecastUnitConversion.convertTemperature(68, "F", TemperatureUnit.CELSIUS))
        assertNull(ForecastUnitConversion.convertTemperature(null, "F", TemperatureUnit.CELSIUS))
    }

    @Test fun windText() {
        assertEquals("5 to 10 mph", ForecastUnitConversion.convertWindText("5 to 10 mph", SpeedUnit.MPH))
        assertEquals("9 kn", ForecastUnitConversion.convertWindText("10 mph", SpeedUnit.KNOTS))
        assertEquals("8 to 16 km/h", ForecastUnitConversion.convertWindText("5 to 10 mph", SpeedUnit.KPH))
        assertNull(ForecastUnitConversion.convertWindText(null, SpeedUnit.KNOTS))
    }
}
