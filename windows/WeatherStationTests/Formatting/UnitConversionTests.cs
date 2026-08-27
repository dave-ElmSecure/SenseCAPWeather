using Microsoft.VisualStudio.TestTools.UnitTesting;
using WeatherStation.Formatting;

namespace WeatherStationTests.Formatting;

/// <summary>
/// Tests for UnitConversion (Formatting/UnitConversion.cs): the raw
/// Celsius/pascal/m-per-s converters and their rounding (1 decimal place,
/// except pascals-to-inHg which rounds to 2).
/// </summary>
[TestClass]
public sealed class UnitConversionTests
{
    /// <summary>Celsius values must convert to Fahrenheit using the standard formula.</summary>
    [TestMethod]
    public void CelsiusToFahrenheit()
    {
        Assert.AreEqual(32.0, UnitConversion.CelsiusToFahrenheit(0));
        Assert.AreEqual(212.0, UnitConversion.CelsiusToFahrenheit(100));
    }

    /// <summary>101325 Pa (1 standard atmosphere) must convert to the textbook 29.92 inHg.</summary>
    [TestMethod]
    public void PascalsToInHg()
    {
        Assert.AreEqual(29.92, UnitConversion.PascalsToInHg(101325), 0.01);
    }

    /// <summary>101325 Pa (1 standard atmosphere) must convert to the textbook 760.0 mmHg.</summary>
    [TestMethod]
    public void PascalsToMmHg()
    {
        Assert.AreEqual(760.0, UnitConversion.PascalsToMmHg(101325), 0.1);
    }

    /// <summary>101325 Pa (1 standard atmosphere) must convert to the textbook 1013.25 hPa (rounded to 1013.3).</summary>
    [TestMethod]
    public void PascalsToHPa()
    {
        Assert.AreEqual(1013.3, UnitConversion.PascalsToHPa(101325), 0.1);
    }

    /// <summary>1 m/s must convert to 1.9 knots (rounded to 1 decimal place).</summary>
    [TestMethod]
    public void MpsToKnots()
    {
        Assert.AreEqual(1.9, UnitConversion.MpsToKnots(1));
    }

    /// <summary>1 m/s must convert to 2.2 mph (rounded to 1 decimal place).</summary>
    [TestMethod]
    public void MpsToMph()
    {
        Assert.AreEqual(2.2, UnitConversion.MpsToMph(1));
    }

    /// <summary>1 m/s must convert to the exact 3.6 km/h.</summary>
    [TestMethod]
    public void MpsToKph()
    {
        Assert.AreEqual(3.6, UnitConversion.MpsToKph(1));
    }

    /// <summary>1 m/s must convert to 710777 smoots/fortnight (1 smoot = 1.7018 m, 1 fortnight = 1,209,600 s), rounded to the nearest whole smoot.</summary>
    [TestMethod]
    public void MpsToSmootsPerFortnight()
    {
        Assert.AreEqual(710777, UnitConversion.MpsToSmootsPerFortnight(1));
    }

    /// <summary>A tiny fractional input must round cleanly to 1 decimal place rather than retaining excess precision.</summary>
    [TestMethod]
    public void RoundsToOneDecimalPlace()
    {
        Assert.AreEqual(32.0, UnitConversion.CelsiusToFahrenheit(0.001));
    }
}

/// <summary>
/// Tests for TemperatureUnit/PressureUnit/SpeedUnit (Formatting/UnitPreferences.cs):
/// each case's Convert() math and Symbol().
/// </summary>
[TestClass]
public sealed class UnitPreferenceTests
{
    /// <summary>TemperatureUnit.Celsius must pass the raw Celsius value through unchanged.</summary>
    [TestMethod]
    public void TemperatureCelsiusIsPassthrough()
    {
        Assert.AreEqual(21, TemperatureUnit.Celsius.Convert(21));
        Assert.AreEqual("°C", TemperatureUnit.Celsius.Symbol());
    }

    /// <summary>TemperatureUnit.Fahrenheit must convert like UnitConversion.CelsiusToFahrenheit.</summary>
    [TestMethod]
    public void TemperatureFahrenheitConverts()
    {
        Assert.AreEqual(32.0, TemperatureUnit.Fahrenheit.Convert(0));
        Assert.AreEqual("°F", TemperatureUnit.Fahrenheit.Symbol());
    }

    /// <summary>Every PressureUnit case must convert from pascals and report the matching symbol.</summary>
    [TestMethod]
    public void PressureUnitsConvert()
    {
        Assert.AreEqual(29.92, PressureUnit.InHg.Convert(101325), 0.01);
        Assert.AreEqual(760.0, PressureUnit.MmHg.Convert(101325), 0.1);
        Assert.AreEqual(1013.3, PressureUnit.HPa.Convert(101325), 0.1);
        Assert.AreEqual("inHg", PressureUnit.InHg.Symbol());
        Assert.AreEqual("mmHg", PressureUnit.MmHg.Symbol());
        Assert.AreEqual("hPa", PressureUnit.HPa.Symbol());
    }

    /// <summary>SpeedUnit.MetersPerSecond must pass the raw m/s value through unchanged; every other case must convert.</summary>
    [TestMethod]
    public void SpeedUnitsConvert()
    {
        Assert.AreEqual(1, SpeedUnit.MetersPerSecond.Convert(1));
        Assert.AreEqual(1.9, SpeedUnit.Knots.Convert(1));
        Assert.AreEqual(2.2, SpeedUnit.Mph.Convert(1));
        Assert.AreEqual(3.6, SpeedUnit.Kph.Convert(1));
        Assert.AreEqual(710777, SpeedUnit.SmootsPerFortnight.Convert(1));
        Assert.AreEqual("s/f", SpeedUnit.SmootsPerFortnight.Symbol());
    }

    /// <summary>The *SortedByLabel lists must list every case in ascending alphabetical order by label, regardless of declaration order.</summary>
    [TestMethod]
    public void AllCasesSortedByLabel()
    {
        CollectionAssert.AreEqual(
            new[] { TemperatureUnit.Celsius, TemperatureUnit.Fahrenheit }, UnitExtensions.TemperatureUnitsSortedByLabel.ToArray());
        CollectionAssert.AreEqual(
            new[] { PressureUnit.HPa, PressureUnit.InHg, PressureUnit.MmHg }, UnitExtensions.PressureUnitsSortedByLabel.ToArray());
        CollectionAssert.AreEqual(
            new[] { SpeedUnit.Kph, SpeedUnit.Knots, SpeedUnit.MetersPerSecond, SpeedUnit.Mph, SpeedUnit.SmootsPerFortnight },
            UnitExtensions.SpeedUnitsSortedByLabel.ToArray());
    }
}

/// <summary>
/// Tests for ReadingFormatter (Formatting/UnitPreferences.cs):
/// DisplayString()'s per-measurement formatting, ChartValue()'s
/// converted-value-plus-unit output, and FormatValue()'s decimal trimming.
/// All parameterized by the caller's UnitPreferences (Settings screen).
/// </summary>
[TestClass]
public sealed class ReadingFormatterTests
{
    /// <summary>Air Temperature must render in whichever TemperatureUnit is selected.</summary>
    [TestMethod]
    public void TemperatureRendersSelectedUnit()
    {
        var fahrenheit = ReadingFormatter.DisplayString("4097", 0, "°C", UnitPreferences.Default);
        Assert.AreEqual("32 °F", fahrenheit);
        var celsius = ReadingFormatter.DisplayString(
            "4097", 0, "°C", new UnitPreferences(TemperatureUnit.Celsius, PressureUnit.InHg, SpeedUnit.Knots));
        Assert.AreEqual("0 °C", celsius);
    }

    /// <summary>Barometric Pressure must render in whichever PressureUnit is selected.</summary>
    [TestMethod]
    public void PressureRendersSelectedUnit()
    {
        var inHg = ReadingFormatter.DisplayString("4101", 101325, "Pa", UnitPreferences.Default);
        Assert.AreEqual("29.92 inHg", inHg);
        var hPa = ReadingFormatter.DisplayString(
            "4101", 101325, "Pa", new UnitPreferences(TemperatureUnit.Fahrenheit, PressureUnit.HPa, SpeedUnit.Knots));
        Assert.AreEqual("1013.3 hPa", hPa);
    }

    /// <summary>Wind Speed must render in whichever SpeedUnit is selected.</summary>
    [TestMethod]
    public void WindSpeedRendersSelectedUnit()
    {
        var knots = ReadingFormatter.DisplayString("4105", 1, "m/s", UnitPreferences.Default);
        Assert.AreEqual("1.9 kn", knots);
        var kph = ReadingFormatter.DisplayString(
            "4105", 1, "m/s", new UnitPreferences(TemperatureUnit.Fahrenheit, PressureUnit.InHg, SpeedUnit.Kph));
        Assert.AreEqual("3.6 km/h", kph);
    }

    /// <summary>Peak Wind Gust must render converted the same way as Wind Speed.</summary>
    [TestMethod]
    public void PeakWindGustRendersSelectedUnit()
    {
        var display = ReadingFormatter.DisplayString("4191", 1, "m/s", UnitPreferences.Default);
        Assert.AreEqual("1.9 kn", display);
    }

    /// <summary>A measurement with no registered formatter must fall back to "&lt;value&gt; &lt;unit&gt;".</summary>
    [TestMethod]
    public void GenericMeasurementUsesRawValueAndUnit()
    {
        var display = ReadingFormatter.DisplayString("4098", 55, "%", UnitPreferences.Default);
        Assert.AreEqual("55 %", display);
    }

    /// <summary>The generic fallback must not leave a trailing space when the unit is empty.</summary>
    [TestMethod]
    public void EmptyUnitOmitsTrailingSpace()
    {
        var display = ReadingFormatter.DisplayString("4190", 3, "", UnitPreferences.Default);
        Assert.AreEqual("3", display);
    }

    /// <summary>ChartValue() for Air Temperature must return the selected unit's converted value and symbol.</summary>
    [TestMethod]
    public void ChartValueForTemperature()
    {
        var (value, unit) = ReadingFormatter.ChartValue("4097", 0, "°C", UnitPreferences.Default);
        Assert.AreEqual(32.0, value);
        Assert.AreEqual("°F", unit);
    }

    /// <summary>ChartValue() for a measurement with no registered converter must pass the raw value/unit through unchanged.</summary>
    [TestMethod]
    public void ChartValueForUnknownMeasurementPassesThrough()
    {
        var (value, unit) = ReadingFormatter.ChartValue("4098", 55, "%", UnitPreferences.Default);
        Assert.AreEqual(55, value);
        Assert.AreEqual("%", unit);
    }

    /// <summary>FormatValue() must drop trailing zeros (1.50 -> "1.5", 1.0 -> "1").</summary>
    [TestMethod]
    public void FormatValueDropsTrailingZeros()
    {
        Assert.AreEqual("1.5", ReadingFormatter.FormatValue(1.50));
        Assert.AreEqual("1", ReadingFormatter.FormatValue(1.0));
    }

    /// <summary>FormatValue() must keep meaningful decimal digits (1.23 stays "1.23").</summary>
    [TestMethod]
    public void FormatValueKeepsSignificantDecimals()
    {
        Assert.AreEqual("1.23", ReadingFormatter.FormatValue(1.23));
    }

    /// <summary>FormatValue() must handle negative whole numbers correctly (-5.0 -> "-5").</summary>
    [TestMethod]
    public void FormatValueHandlesNegativeNumbers()
    {
        Assert.AreEqual("-5", ReadingFormatter.FormatValue(-5.0));
    }
}
