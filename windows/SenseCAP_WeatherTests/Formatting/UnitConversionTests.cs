using System.Globalization;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Formatting;

namespace SenseCAP_WeatherTests.Formatting;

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
/// converted-value-plus-unit output, and FormatValue()'s agreement with the
/// web dashboard's own Python "%g" formatting.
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

    /// <summary>Both rain measurements must always render with exactly one decimal place, whatever precision the raw figure carries.</summary>
    [TestMethod]
    public void RainRendersOneDecimalPlace()
    {
        // A rolling 24h total is a sum of 0.254 mm tipping-bucket
        // increments, which "g6" would render as "3.048".
        Assert.AreEqual("3.0 mm", ReadingFormatter.DisplayString("4213", 3.048, "mm", UnitPreferences.Default));
        Assert.AreEqual("0.8 mm/hour", ReadingFormatter.DisplayString("4113", 0.762, "mm/hour", UnitPreferences.Default));
    }

    /// <summary>A whole-number rain figure must keep its decimal place rather than rendering bare.</summary>
    [TestMethod]
    public void WholeNumberRainKeepsItsDecimalPlace()
    {
        Assert.AreEqual("0.0 mm", ReadingFormatter.DisplayString("4213", 0, "mm", UnitPreferences.Default));
        Assert.AreEqual("12.0 mm", ReadingFormatter.DisplayString("4213", 12, "mm", UnitPreferences.Default));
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

    /// <summary>
    /// FormatValue() must agree with Python's f"{value:g}" — the web
    /// dashboard's formatter (_weather_readings.py's format_value) — so one
    /// reading renders identically in both places. Every expectation below is
    /// the literal output of the corresponding Python f-string; the first two
    /// are cases an earlier "2 decimal places" implementation got wrong in
    /// opposite directions.
    /// </summary>
    [TestMethod]
    public void FormatValueMatchesPythonGeneralFormat()
    {
        Assert.AreEqual("0.254", ReadingFormatter.FormatValue(0.254));
        Assert.AreEqual("12345.7", ReadingFormatter.FormatValue(12345.678));
        Assert.AreEqual("0.123457", ReadingFormatter.FormatValue(0.123456789));
        Assert.AreEqual("1013.25", ReadingFormatter.FormatValue(1013.25));
        Assert.AreEqual("120000", ReadingFormatter.FormatValue(120000.0));
        Assert.AreEqual("0", ReadingFormatter.FormatValue(0.0));
    }

    /// <summary>
    /// FormatValue() must switch to exponential notation at the same
    /// thresholds %g does (exponent &lt; -4, or &gt;= 6), including the carry
    /// case where rounding to 6 significant digits pushes a value up into the
    /// next exponent.
    /// </summary>
    [TestMethod]
    public void FormatValueUsesExponentialNotationAtTheSameThresholdsAsPython()
    {
        Assert.AreEqual("1e+06", ReadingFormatter.FormatValue(1000000.0));
        Assert.AreEqual("1.23457e+06", ReadingFormatter.FormatValue(1234567.0));
        Assert.AreEqual("999999", ReadingFormatter.FormatValue(999999.4));
        Assert.AreEqual("1e+06", ReadingFormatter.FormatValue(999999.6));
        Assert.AreEqual("0.0001", ReadingFormatter.FormatValue(0.0001));
        Assert.AreEqual("1e-05", ReadingFormatter.FormatValue(0.00001));
    }

    /// <summary>FormatValue() must use "." as the decimal separator regardless of the machine's locale, matching the web dashboard's own invariant output.</summary>
    [TestMethod]
    public void FormatValueIsCultureInvariant()
    {
        var original = CultureInfo.CurrentCulture;
        try
        {
            CultureInfo.CurrentCulture = new CultureInfo("de-DE");
            Assert.AreEqual("1.23", ReadingFormatter.FormatValue(1.23));
        }
        finally
        {
            CultureInfo.CurrentCulture = original;
        }
    }
}
