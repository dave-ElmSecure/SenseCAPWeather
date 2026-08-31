using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>
/// Tests for WeatherIconKey (Models/Forecast.cs): its NWS shortForecast-
/// keyword matching (ForCondition) and Open-Meteo WMO weather-code matching
/// (ForWMOCode), including keyword-precedence and day/night variants.
/// </summary>
[TestClass]
public sealed class WeatherIconKeyTests
{
    /// <summary>"Thunderstorm(s)" text must map to Storm, taking priority over any other keyword present.</summary>
    [TestMethod]
    public void ThunderstormWinsOverEverything() =>
        Assert.AreEqual(WeatherIconKey.Storm, WeatherIconKeyExtensions.ForCondition("Thunderstorms likely", true));

    /// <summary>"Snow" text must map to Snow.</summary>
    [TestMethod]
    public void Snow() => Assert.AreEqual(WeatherIconKey.Snow, WeatherIconKeyExtensions.ForCondition("Snow showers", true));

    /// <summary>"Rain" text must map to Rain.</summary>
    [TestMethod]
    public void Rain() => Assert.AreEqual(WeatherIconKey.Rain, WeatherIconKeyExtensions.ForCondition("Light rain", true));

    /// <summary>"Fog" text must map to Fog.</summary>
    [TestMethod]
    public void Fog() => Assert.AreEqual(WeatherIconKey.Fog, WeatherIconKeyExtensions.ForCondition("Patchy fog", true));

    /// <summary>"Cloudy" text must map to Cloud by day and CloudMoon by night.</summary>
    [TestMethod]
    public void CloudyDaytimeVsNighttime()
    {
        Assert.AreEqual(WeatherIconKey.Cloud, WeatherIconKeyExtensions.ForCondition("Cloudy", true));
        Assert.AreEqual(WeatherIconKey.CloudMoon, WeatherIconKeyExtensions.ForCondition("Cloudy", false));
    }

    /// <summary>"Partly Cloudy" must resolve to Cloud since the cloudy/overcast check runs before the partly/mostly check.</summary>
    [TestMethod]
    public void CloudyWordingWinsOverPartlyWording() =>
        Assert.AreEqual(WeatherIconKey.Cloud, WeatherIconKeyExtensions.ForCondition("Partly Cloudy", true));

    /// <summary>"Partly"/"Mostly" wording must map to CloudSun by day and CloudMoon by night.</summary>
    [TestMethod]
    public void PartlySunnyDaytimeVsNighttime()
    {
        Assert.AreEqual(WeatherIconKey.CloudSun, WeatherIconKeyExtensions.ForCondition("Partly Sunny", true));
        Assert.AreEqual(WeatherIconKey.CloudMoon, WeatherIconKeyExtensions.ForCondition("Mostly Clear", false));
    }

    /// <summary>Plain clear-sky text must map to Sun by day and Moon by night.</summary>
    [TestMethod]
    public void ClearDaytimeVsNighttime()
    {
        Assert.AreEqual(WeatherIconKey.Sun, WeatherIconKeyExtensions.ForCondition("Sunny", true));
        Assert.AreEqual(WeatherIconKey.Moon, WeatherIconKeyExtensions.ForCondition("Clear", false));
    }

    /// <summary>WMO codes 95/99 (thunderstorm) must map to Storm.</summary>
    [TestMethod]
    public void WMOCodeStorm()
    {
        Assert.AreEqual(WeatherIconKey.Storm, WeatherIconKeyExtensions.ForWMOCode(95, true));
        Assert.AreEqual(WeatherIconKey.Storm, WeatherIconKeyExtensions.ForWMOCode(99, true));
    }

    /// <summary>WMO code 71 (slight snow) must map to Snow.</summary>
    [TestMethod]
    public void WMOCodeSnow() => Assert.AreEqual(WeatherIconKey.Snow, WeatherIconKeyExtensions.ForWMOCode(71, true));

    /// <summary>WMO code 61 (slight rain) must map to Rain.</summary>
    [TestMethod]
    public void WMOCodeRain() => Assert.AreEqual(WeatherIconKey.Rain, WeatherIconKeyExtensions.ForWMOCode(61, true));

    /// <summary>WMO code 45 (fog) must map to Fog.</summary>
    [TestMethod]
    public void WMOCodeFog() => Assert.AreEqual(WeatherIconKey.Fog, WeatherIconKeyExtensions.ForWMOCode(45, true));

    /// <summary>WMO code 3 (overcast) must map to Cloud by day and CloudMoon by night.</summary>
    [TestMethod]
    public void WMOCodeOvercast()
    {
        Assert.AreEqual(WeatherIconKey.Cloud, WeatherIconKeyExtensions.ForWMOCode(3, true));
        Assert.AreEqual(WeatherIconKey.CloudMoon, WeatherIconKeyExtensions.ForWMOCode(3, false));
    }

    /// <summary>WMO code 2 (partly cloudy) must map to CloudSun by day and CloudMoon by night.</summary>
    [TestMethod]
    public void WMOCodePartlyCloudy()
    {
        Assert.AreEqual(WeatherIconKey.CloudSun, WeatherIconKeyExtensions.ForWMOCode(2, true));
        Assert.AreEqual(WeatherIconKey.CloudMoon, WeatherIconKeyExtensions.ForWMOCode(2, false));
    }

    /// <summary>WMO code 0 (clear) and any unrecognized code must fall back to Sun/Moon by day/night.</summary>
    [TestMethod]
    public void WMOCodeClearOrUnrecognizedFallsBackToSunMoon()
    {
        Assert.AreEqual(WeatherIconKey.Sun, WeatherIconKeyExtensions.ForWMOCode(0, true));
        Assert.AreEqual(WeatherIconKey.Moon, WeatherIconKeyExtensions.ForWMOCode(0, false));
        Assert.AreEqual(WeatherIconKey.Sun, WeatherIconKeyExtensions.ForWMOCode(12345, true));
    }
}

/// <summary>
/// Tests for ForecastUnitConversion (Models/Forecast.cs): ConvertTemperature()'s
/// °F/°C normalization and ConvertWindText()'s regex-based mph text
/// parsing/rebuilding.
/// </summary>
[TestClass]
public sealed class ForecastUnitConversionTests
{
    /// <summary>Converting an NWS Fahrenheit reading to the Fahrenheit TemperatureUnit must round-trip to the same whole number.</summary>
    [TestMethod]
    public void TemperatureFahrenheitTargetMatchesNWSValue() =>
        Assert.AreEqual(68, ForecastUnitConversion.ConvertTemperature(68, "F", TemperatureUnit.Fahrenheit));

    /// <summary>Converting an NWS Fahrenheit reading to the Celsius TemperatureUnit must use the standard formula, rounded to a whole degree.</summary>
    [TestMethod]
    public void TemperatureCelsiusTargetConverts() =>
        Assert.AreEqual(20, ForecastUnitConversion.ConvertTemperature(68, "F", TemperatureUnit.Celsius));

    /// <summary>A null temperature must return null rather than crashing.</summary>
    [TestMethod]
    public void TemperatureNullValueReturnsNull() =>
        Assert.IsNull(ForecastUnitConversion.ConvertTemperature(null, "F", TemperatureUnit.Celsius));

    /// <summary>Choosing mph must return the source text verbatim, avoiding a lossy mph->m/s->mph round-trip.</summary>
    [TestMethod]
    public void WindTextMphTargetLeavesTextUnchanged() =>
        Assert.AreEqual("5 to 10 mph", ForecastUnitConversion.ConvertWindText("5 to 10 mph", SpeedUnit.Mph));

    /// <summary>A single "X mph" value must convert to the target unit's number and suffix.</summary>
    [TestMethod]
    public void WindTextSingleValueConverts() =>
        Assert.AreEqual("9 kn", ForecastUnitConversion.ConvertWindText("10 mph", SpeedUnit.Knots));

    /// <summary>A "X to Y mph" range must have both numbers converted, keeping the "to"/unit shape.</summary>
    [TestMethod]
    public void WindTextRangeValueConvertsBothNumbers() =>
        Assert.AreEqual("8 to 16 km/h", ForecastUnitConversion.ConvertWindText("5 to 10 mph", SpeedUnit.Kph));

    /// <summary>A null wind-text string must return null rather than crashing.</summary>
    [TestMethod]
    public void WindTextNullValueReturnsNull() =>
        Assert.IsNull(ForecastUnitConversion.ConvertWindText(null, SpeedUnit.Knots));
}
