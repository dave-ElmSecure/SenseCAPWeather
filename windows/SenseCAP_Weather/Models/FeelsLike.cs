namespace SenseCAP_Weather.Models;

/// <summary>
/// "Feels like" temperature for the Air Temperature tile — the US National
/// Weather Service's wind chill and heat index formulas, from the station's
/// own temperature, humidity, and wind speed. Shown only when one applies
/// and differs from the actual temperature by at least
/// <see cref="MinimumDifferenceF"/>. A line-for-line port of macos/'s
/// <c>FeelsLike.swift</c>.
/// </summary>
public static class FeelsLike
{
    /// <summary>Smallest gap from the actual temperature worth showing, in °F — 1 °F.</summary>
    public const double MinimumDifferenceF = 1.0;

    /// <summary>Computes the feels-like temperature. Wind chill (NWS 2001) applies at or below 50 °F with wind of at least 3 mph; heat index at or above 80 °F (NWS's simple formula, then the Rothfusz regression with its low/high-humidity adjustments once the simple result reaches 80 °F).</summary>
    /// <param name="airC">Air temperature, °C ("4097").</param>
    /// <param name="humidity">Relative humidity 0–100 % ("4098"), or null if not reported (no heat index then).</param>
    /// <param name="windMetersPerSecond">Wind speed, m/s ("4105"), or null if not reported (no wind chill then).</param>
    /// <returns>The feels-like temperature in °C rounded to 0.1, or null when neither formula applies or the result is within <see cref="MinimumDifferenceF"/> of the actual temperature.</returns>
    public static double? TemperatureC(double airC, double? humidity, double? windMetersPerSecond)
    {
        var tempF = airC * 9 / 5 + 32;
        double? feelsF = null;
        if (tempF <= 50 && windMetersPerSecond is { } wind)
        {
            var windMph = wind * 2.236936;
            if (windMph >= 3)
            {
                var v = Math.Pow(windMph, 0.16);
                feelsF = 35.74 + 0.6215 * tempF - 35.75 * v + 0.4275 * tempF * v;
            }
        }
        else if (tempF >= 80 && humidity is { } rh)
        {
            feelsF = HeatIndexF(tempF, rh);
        }
        if (feelsF is not { } feels || Math.Abs(feels - tempF) < MinimumDifferenceF)
        {
            return null;
        }
        return Math.Round((feels - 32) * 5 / 9 * 10, MidpointRounding.AwayFromZero) / 10;
    }

    /// <summary>The NWS heat index.</summary>
    /// <param name="t">Air temperature, °F.</param>
    /// <param name="rh">Relative humidity, 0–100 %.</param>
    /// <returns>The heat index, °F.</returns>
    private static double HeatIndexF(double t, double rh)
    {
        var simple = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094);
        if ((simple + t) / 2 < 80)
        {
            return simple;
        }
        var hi = -42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
            - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
            + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh;
        if (rh < 13 && t >= 80 && t <= 112)
        {
            hi -= (13 - rh) / 4 * Math.Sqrt((17 - Math.Abs(t - 95)) / 17);
        }
        else if (rh > 85 && t >= 80 && t <= 87)
        {
            hi += (rh - 85) / 10 * ((87 - t) / 5);
        }
        return hi;
    }
}
