namespace SenseCAP_Weather.Formatting;

/// <summary>
/// Human-facing unit conversions — mirrors the conversion math in
/// apache/cgi-bin/_weather_readings.py exactly (same constants), so a
/// reading looks identical whether viewed on the web dashboard or here.
/// Each measurement's *selection* between these (Celsius vs Fahrenheit,
/// etc.) lives in UnitPreferences.cs; this class is just the raw math.
/// </summary>
public static class UnitConversion
{
    /// <summary>Converts a Celsius temperature to Fahrenheit, rounded to 1 decimal place.</summary>
    /// <param name="celsius">Temperature in degrees Celsius.</param>
    /// <returns>The Fahrenheit value.</returns>
    public static double CelsiusToFahrenheit(double celsius) => Round10(celsius * 9 / 5 + 32);

    /// <summary>
    /// Converts a Fahrenheit temperature to Celsius — the inverse of
    /// <see cref="CelsiusToFahrenheit"/>. Used by Views/ForecastCards to
    /// normalize NWS/Open-Meteo's forecast temperatures (always reported in
    /// °F — see Models/Forecast.cs) into this class's canonical Celsius
    /// before running them through <c>TemperatureUnit.Convert(celsius:)</c>,
    /// the same way SenseCAP's own (already-Celsius) readings do.
    /// </summary>
    /// <param name="fahrenheit">Temperature in degrees Fahrenheit.</param>
    /// <returns>The Celsius value.</returns>
    public static double FahrenheitToCelsius(double fahrenheit) => Round10((fahrenheit - 32) * 5 / 9);

    /// <summary>Converts a pressure reading from pascals to inches of mercury, rounded to 2 decimal places.</summary>
    /// <param name="pascals">Pressure in pascals (Pa).</param>
    /// <returns>The inHg value.</returns>
    public static double PascalsToInHg(double pascals) => Round100(pascals * 0.0002953);

    /// <summary>Converts a pressure reading from pascals to millimeters of mercury, rounded to 1 decimal place.</summary>
    /// <param name="pascals">Pressure in pascals (Pa).</param>
    /// <returns>The mmHg value.</returns>
    public static double PascalsToMmHg(double pascals) => Round10(pascals / 133.322);

    /// <summary>Converts a pressure reading from pascals to hectopascals, rounded to 1 decimal place.</summary>
    /// <param name="pascals">Pressure in pascals (Pa).</param>
    /// <returns>The hPa value.</returns>
    public static double PascalsToHPa(double pascals) => Round10(pascals / 100);

    /// <summary>Converts a speed reading from meters/second to knots, rounded to 1 decimal place.</summary>
    /// <param name="metersPerSecond">Speed in meters per second (m/s).</param>
    /// <returns>The knots value.</returns>
    public static double MpsToKnots(double metersPerSecond) => Round10(metersPerSecond * 1.943844);

    /// <summary>Converts a speed reading from meters/second to miles/hour, rounded to 1 decimal place.</summary>
    /// <param name="metersPerSecond">Speed in meters per second (m/s).</param>
    /// <returns>The mph value.</returns>
    public static double MpsToMph(double metersPerSecond) => Round10(metersPerSecond * 2.236936);

    /// <summary>Converts a speed reading from meters/second to kilometers/hour, rounded to 1 decimal place.</summary>
    /// <param name="metersPerSecond">Speed in meters per second (m/s).</param>
    /// <returns>The km/h value.</returns>
    public static double MpsToKph(double metersPerSecond) => Round10(metersPerSecond * 3.6);

    /// <summary>One smoot, in meters — the height of Oliver R. Smoot, used since 1958 to mark off Cambridge, Massachusetts's Harvard Bridge in 5'7" increments (https://en.wikipedia.org/wiki/Smoot).</summary>
    private const double SmootMeters = 1.7018;

    /// <summary>One fortnight, in seconds (14 days).</summary>
    private const double FortnightSeconds = 14 * 24 * 3600;

    /// <summary>
    /// Converts a speed reading from meters/second to smoots/fortnight, a
    /// deliberately whimsical unit choice (see <see cref="SmootMeters"/>) —
    /// rounded to the nearest whole smoot/fortnight, since at this unit's
    /// scale (a light breeze already runs well into the millions) a
    /// fractional smoot carries no meaningful precision.
    /// </summary>
    /// <param name="metersPerSecond">Speed in meters per second (m/s).</param>
    /// <returns>The smoots/fortnight value.</returns>
    public static double MpsToSmootsPerFortnight(double metersPerSecond) =>
        Math.Round(metersPerSecond * FortnightSeconds / SmootMeters, MidpointRounding.AwayFromZero);

    /// <summary>
    /// Converts a speed reading from miles/hour to meters/second — the
    /// inverse of <see cref="MpsToMph"/>. Used by Views/ForecastCards to
    /// normalize the numbers parsed out of NWS/Open-Meteo's wind-speed/gust
    /// text (always reported in mph — see Models/Forecast.cs) into this
    /// class's canonical m/s before running them through
    /// <c>SpeedUnit.Convert(metersPerSecond:)</c>, the same way SenseCAP's
    /// own (already-m/s) readings do.
    /// </summary>
    /// <param name="milesPerHour">Speed in miles per hour.</param>
    /// <returns>The m/s value (unrounded — an intermediate step, not a final display value; whatever <c>SpeedUnit.Convert</c> computes from it next does the actual display-rounding).</returns>
    public static double MphToMps(double milesPerHour) => milesPerHour / 2.236936;

    /// <summary>Rounds <paramref name="value"/> to 1 decimal place.</summary>
    private static double Round10(double value) => Math.Round(value * 10, MidpointRounding.AwayFromZero) / 10;

    /// <summary>Rounds <paramref name="value"/> to 2 decimal places — used for inHg, where 1 decimal (as <see cref="Round10"/> gives every other conversion here) is too coarse to show meaningful pressure movement.</summary>
    private static double Round100(double value) => Math.Round(value * 100, MidpointRounding.AwayFromZero) / 100;
}
