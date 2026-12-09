using System.Globalization;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Formatting;

/// <summary>
/// User-selectable display unit for Temperature (measurement_id
/// "4097"). SenseCAP's own raw unit is Celsius, so <see cref="Celsius"/> is
/// a pass-through and <see cref="Fahrenheit"/> is the only real conversion.
/// </summary>
public enum TemperatureUnit
{
    Celsius,
    Fahrenheit,
}

/// <summary>
/// User-selectable display unit for Barometric Pressure (measurement_id
/// "4101"). SenseCAP's own raw unit is pascals; every case here is a
/// conversion away from it (Pa itself isn't offered as a display option).
/// </summary>
public enum PressureUnit
{
    InHg,
    MmHg,
    HPa,
}

/// <summary>
/// User-selectable display unit for Wind Speed / Peak Wind Gust
/// (measurement_ids "4105"/"4191"). SenseCAP's own raw unit is
/// meters/second, so <see cref="MetersPerSecond"/> is a pass-through.
/// </summary>
public enum SpeedUnit
{
    MetersPerSecond,
    Knots,
    Mph,
    Kph,
    /// <summary>Smoots per fortnight — a whimsical option (the smoot is Oliver R. Smoot's height, used since 1958 to mark off Cambridge, Massachusetts's Harvard Bridge: https://en.wikipedia.org/wiki/Smoot; a fortnight is 14 days), included alongside the serious units above by request.</summary>
    SmootsPerFortnight,
}

/// <summary>Extension helpers for the three unit enums above — label/symbol/conversion, plus the alphabetically-sorted picker ordering UnitsSettingsView uses.</summary>
public static class UnitExtensions
{
    /// <summary>Label shown in the unit picker.</summary>
    public static string Label(this TemperatureUnit unit) => unit switch
    {
        TemperatureUnit.Celsius => Loc.T("Celsius (°C)"),
        TemperatureUnit.Fahrenheit => Loc.T("Fahrenheit (°F)"),
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary>Short unit suffix shown alongside a formatted value.</summary>
    public static string Symbol(this TemperatureUnit unit) => unit switch
    {
        TemperatureUnit.Celsius => "°C",
        TemperatureUnit.Fahrenheit => "°F",
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary>Converts a raw Celsius value (SenseCAP's own unit) to this unit.</summary>
    /// <param name="unit">The unit to convert to.</param>
    /// <param name="celsius">Temperature in degrees Celsius.</param>
    /// <returns>The value in <paramref name="unit"/>.</returns>
    public static double Convert(this TemperatureUnit unit, double celsius) => unit switch
    {
        TemperatureUnit.Celsius => celsius,
        TemperatureUnit.Fahrenheit => UnitConversion.CelsiusToFahrenheit(celsius),
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary>Label shown in the unit picker.</summary>
    public static string Label(this PressureUnit unit) => unit switch
    {
        PressureUnit.InHg => Loc.T("Inches of Mercury (inHg)"),
        PressureUnit.MmHg => Loc.T("Millimeters of Mercury (mmHg)"),
        PressureUnit.HPa => Loc.T("Hectopascals (hPa)"),
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary>Short unit suffix shown alongside a formatted value.</summary>
    public static string Symbol(this PressureUnit unit) => unit switch
    {
        PressureUnit.InHg => "inHg",
        PressureUnit.MmHg => "mmHg",
        PressureUnit.HPa => "hPa",
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary>Converts a raw pascal value (SenseCAP's own unit) to this unit.</summary>
    /// <param name="unit">The unit to convert to.</param>
    /// <param name="pascals">Pressure in pascals.</param>
    /// <returns>The value in <paramref name="unit"/>.</returns>
    public static double Convert(this PressureUnit unit, double pascals) => unit switch
    {
        PressureUnit.InHg => UnitConversion.PascalsToInHg(pascals),
        PressureUnit.MmHg => UnitConversion.PascalsToMmHg(pascals),
        PressureUnit.HPa => UnitConversion.PascalsToHPa(pascals),
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary>Label shown in the unit picker.</summary>
    public static string Label(this SpeedUnit unit) => unit switch
    {
        SpeedUnit.MetersPerSecond => Loc.T("Meters/Second (m/s)"),
        SpeedUnit.Knots => Loc.T("Knots (kn)"),
        SpeedUnit.Mph => Loc.T("Miles/Hour (mph)"),
        SpeedUnit.Kph => Loc.T("Kilometers/Hour (km/h)"),
        SpeedUnit.SmootsPerFortnight => Loc.T("Smoots/Fortnight (s/f)"),
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary>Short unit suffix shown alongside a formatted value.</summary>
    public static string Symbol(this SpeedUnit unit) => unit switch
    {
        SpeedUnit.MetersPerSecond => "m/s",
        SpeedUnit.Knots => "kn",
        SpeedUnit.Mph => "mph",
        SpeedUnit.Kph => "km/h",
        SpeedUnit.SmootsPerFortnight => "s/f",
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary>Converts a raw meters/second value (SenseCAP's own unit) to this unit.</summary>
    /// <param name="unit">The unit to convert to.</param>
    /// <param name="metersPerSecond">Speed in meters per second.</param>
    /// <returns>The value in <paramref name="unit"/>.</returns>
    public static double Convert(this SpeedUnit unit, double metersPerSecond) => unit switch
    {
        SpeedUnit.MetersPerSecond => metersPerSecond,
        SpeedUnit.Knots => UnitConversion.MpsToKnots(metersPerSecond),
        SpeedUnit.Mph => UnitConversion.MpsToMph(metersPerSecond),
        SpeedUnit.Kph => UnitConversion.MpsToKph(metersPerSecond),
        SpeedUnit.SmootsPerFortnight => UnitConversion.MpsToSmootsPerFortnight(metersPerSecond),
        _ => throw new ArgumentOutOfRangeException(nameof(unit)),
    };

    /// <summary><see cref="TemperatureUnit"/>'s cases sorted alphabetically by <see cref="Label(TemperatureUnit)"/> — what UnitsSettingsView's pickers actually iterate, so adding a new case never has to worry about where in the (otherwise meaningful) declaration order it goes.</summary>
    public static readonly IReadOnlyList<TemperatureUnit> TemperatureUnitsSortedByLabel =
        Enum.GetValues<TemperatureUnit>().OrderBy(u => u.Label(), StringComparer.Create(CultureInfo.CurrentCulture, ignoreCase: true)).ToList();

    /// <summary><see cref="PressureUnit"/>'s cases sorted alphabetically by label.</summary>
    public static readonly IReadOnlyList<PressureUnit> PressureUnitsSortedByLabel =
        Enum.GetValues<PressureUnit>().OrderBy(u => u.Label(), StringComparer.Create(CultureInfo.CurrentCulture, ignoreCase: true)).ToList();

    /// <summary><see cref="SpeedUnit"/>'s cases sorted alphabetically by label.</summary>
    public static readonly IReadOnlyList<SpeedUnit> SpeedUnitsSortedByLabel =
        Enum.GetValues<SpeedUnit>().OrderBy(u => u.Label(), StringComparer.Create(CultureInfo.CurrentCulture, ignoreCase: true)).ToList();
}

/// <summary>
/// The defaults every unit preference starts at — chosen to match this
/// app's single-unit conversions from before per-user unit selection
/// existed (Fahrenheit, inHg, knots), so a fresh install looks the same as
/// before. Mirrors UnitPreferenceKeys' defaults in the iOS/macOS apps
/// (there, also the persisted <c>@AppStorage</c> key names — this port's
/// equivalent persistence lives in <c>Models.AppSettings</c> instead).
/// </summary>
public static class UnitPreferenceDefaults
{
    public const TemperatureUnit Temperature = TemperatureUnit.Fahrenheit;
    public const PressureUnit Pressure = PressureUnit.InHg;
    public const SpeedUnit Speed = SpeedUnit.Knots;
}

/// <summary>
/// The three unit choices bundled together — a convenience for call sites
/// (<see cref="ReadingFormatter"/>) that need all three at once rather than
/// one preference value apiece.
/// </summary>
/// <param name="Temperature">The selected temperature unit.</param>
/// <param name="Pressure">The selected pressure unit.</param>
/// <param name="Speed">The selected wind-speed unit.</param>
public sealed record UnitPreferences(TemperatureUnit Temperature, PressureUnit Pressure, SpeedUnit Speed)
{
    /// <summary>The same defaults <see cref="UnitPreferenceDefaults"/> documents — used by tests that don't need a live, persisted value.</summary>
    public static readonly UnitPreferences Default = new(
        UnitPreferenceDefaults.Temperature, UnitPreferenceDefaults.Pressure, UnitPreferenceDefaults.Speed);
}

/// <summary>
/// Per-measurement display string for the "latest reading" tiles — mirrors
/// MEASUREMENT_FORMATTERS in _weather_readings.py, parameterized by the
/// caller's current <see cref="UnitPreferences"/> (Settings screen) rather
/// than a single hardcoded unit per measurement.
/// </summary>
public static class ReadingFormatter
{
    /// <summary>
    /// Builds the display string for one reading's tile.
    /// </summary>
    /// <param name="measurementID">SenseCAP measurement_id string identifying the reading type; determines which conversion (if any) is applied.</param>
    /// <param name="value">The raw measurement value, in SenseCAP's own unit.</param>
    /// <param name="unit">SenseCAP's own unit string, used for measurements with no registered conversion.</param>
    /// <param name="preferences">The user's currently-selected display units.</param>
    /// <returns>e.g. "69.8 °F" for temperature, "29.92 inHg" for pressure, "5.2 kn" for wind speed/gust (all per <paramref name="preferences"/>), or "&lt;value&gt; &lt;unit&gt;" for anything else.</returns>
    public static string DisplayString(string measurementID, double value, string unit, UnitPreferences preferences) => measurementID switch
    {
        "4097" => $"{FormatValue(preferences.Temperature.Convert(value))} {preferences.Temperature.Symbol()}",
        "4101" => $"{FormatValue(preferences.Pressure.Convert(value))} {preferences.Pressure.Symbol()}",
        "4105" or "4191" => $"{FormatValue(preferences.Speed.Convert(value))} {preferences.Speed.Symbol()}",
        // Rainfall (hourly) / Rain (Last 24h): always exactly one decimal
        // place, rather than FormatValue's significant-digits behavior — a
        // rain figure is a sum of tipping-bucket increments (0.254 mm
        // apiece), so "g6" renders a long tail of digits that reads as
        // precision the measurement doesn't have.
        "4113" or "4213" => unit.Length == 0
            ? value.ToString("F1", CultureInfo.InvariantCulture)
            : $"{value.ToString("F1", CultureInfo.InvariantCulture)} {unit}",
        _ => unit.Length == 0 ? FormatValue(value) : $"{FormatValue(value)} {unit}",
    };

    /// <summary>
    /// A single numeric value + its display unit, for the history chart.
    /// Mirrors MEASUREMENT_VALUE_CONVERTERS in _weather_readings.py, also
    /// parameterized by <paramref name="preferences"/>.
    /// </summary>
    /// <param name="measurementID">SenseCAP measurement_id string identifying the reading type; determines which conversion (if any) is applied.</param>
    /// <param name="rawValue">The raw measurement value, in SenseCAP's own unit.</param>
    /// <param name="fallbackUnit">Unit string to report when <paramref name="measurementID"/> has no registered converter (<paramref name="rawValue"/> is then used as-is).</param>
    /// <param name="preferences">The user's currently-selected display units.</param>
    /// <returns>A <c>(value, unit)</c> tuple: the converted value and its display unit, or <c>(rawValue, fallbackUnit)</c> when unconverted.</returns>
    public static (double Value, string Unit) ChartValue(string measurementID, double rawValue, string fallbackUnit, UnitPreferences preferences) => measurementID switch
    {
        "4097" => (preferences.Temperature.Convert(rawValue), preferences.Temperature.Symbol()),
        "4101" => (preferences.Pressure.Convert(rawValue), preferences.Pressure.Symbol()),
        "4105" or "4191" => (preferences.Speed.Convert(rawValue), preferences.Speed.Symbol()),
        _ => (rawValue, fallbackUnit),
    };

    /// <summary>
    /// Trims to a sane number of decimals without dropping meaningful
    /// precision, matching Python's <c>f"{value:g}"</c> used throughout the
    /// web app exactly, so one reading renders identically in both places.
    ///
    /// .NET's "g6" and C/Python's <c>%g</c> specify the same thing — 6
    /// significant digits, insignificant trailing zeros dropped, and the
    /// switch to exponential notation at the same exponent thresholds
    /// (&lt; -4, or &gt;= 6) — so this is the match rather than an
    /// approximation of one. An earlier version hand-rolled "whole number,
    /// else 2 decimal places" instead, which quietly disagreed with the web
    /// dashboard in both directions: it truncated a 0.254 mm rainfall
    /// reading to "0.25", and rendered 12345.678 as "12345.68" where the web
    /// showed "12345.7". <see cref="CultureInfo.InvariantCulture"/> keeps the
    /// separator a "." on a machine whose locale would otherwise use ",".
    /// </summary>
    /// <param name="value">The numeric value to format.</param>
    /// <returns><paramref name="value"/> rendered to 6 significant digits, trailing zeros trimmed.</returns>
    public static string FormatValue(double value) => value.ToString("g6", CultureInfo.InvariantCulture);
}
