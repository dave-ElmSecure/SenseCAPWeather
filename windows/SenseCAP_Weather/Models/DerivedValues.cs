namespace SenseCAP_Weather.Models;

/// <summary>
/// Derived values for the Derived card: NWS heat index and wind chill (each
/// shown whenever it's defined, unlike <see cref="FeelsLike"/>'s single
/// figure), heating/cooling degree days, and Hargreaves reference
/// evapotranspiration. All metric. A line-for-line port of
/// apache/cgi-bin/_derived.py and Models/DerivedValues.swift.
/// </summary>
public static class DerivedValues
{
    /// <summary>Air temperature at or above which the heat index is defined, °F.</summary>
    public const double HeatIndexMinF = 80;

    /// <summary>Air temperature at or below which the wind chill is defined, °F.</summary>
    public const double WindChillMaxF = 50;

    /// <summary>Wind speed at or above which the wind chill is defined, mph.</summary>
    public const double WindChillMinMph = 3;

    /// <summary>Degree-day base: 65 °F (18.333 °C), the US convention.</summary>
    public const double DegreeDayBaseC = (65.0 - 32.0) * 5.0 / 9.0;

    /// <summary>Solar constant, MJ m⁻² min⁻¹ (FAO-56 eq. 21).</summary>
    public const double SolarConstant = 0.0820;

    /// <summary>MJ m⁻² day⁻¹ to mm/day of evaporation (FAO-56 eq. 20).</summary>
    public const double MjToMm = 0.408;

    /// <summary>The NWS heat index in °C (0.1), or null below 80 °F or without humidity.</summary>
    public static double? HeatIndexC(double? airC, double? humidity)
    {
        if (airC is not { } c || humidity is not { } rh)
        {
            return null;
        }
        var t = c * 9 / 5 + 32;
        if (t < HeatIndexMinF)
        {
            return null;
        }
        var hi = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094);
        if ((hi + t) / 2 >= 80)
        {
            hi = -42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
                - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
                + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh;
            if (rh < 13 && t <= 112)
            {
                hi -= (13 - rh) / 4 * Math.Sqrt((17 - Math.Abs(t - 95)) / 17);
            }
            else if (rh > 85 && t <= 87)
            {
                hi += (rh - 85) / 10 * ((87 - t) / 5);
            }
        }
        return Math.Round((hi - 32) * 5 / 9, 1, MidpointRounding.AwayFromZero);
    }

    /// <summary>The NWS (2001) wind chill in °C (0.1), or null above 50 °F, under 3 mph, or without wind.</summary>
    public static double? WindChillC(double? airC, double? windMetersPerSecond)
    {
        if (airC is not { } c || windMetersPerSecond is not { } wind)
        {
            return null;
        }
        var t = c * 9 / 5 + 32;
        var mph = wind * 2.236936;
        if (t > WindChillMaxF || mph < WindChillMinMph)
        {
            return null;
        }
        var v = Math.Pow(mph, 0.16);
        var f = 35.74 + 0.6215 * t - 35.75 * v + 0.4275 * t * v;
        return Math.Round((f - 32) * 5 / 9, 1, MidpointRounding.AwayFromZero);
    }

    /// <summary>Heating and cooling degree days (°C·days, ≥ 0) for one day by the mean-temperature method.</summary>
    public static (double Heating, double Cooling) DegreeDays(double minC, double maxC)
    {
        var mean = (minC + maxC) / 2;
        return (Math.Max(0, DegreeDayBaseC - mean), Math.Max(0, mean - DegreeDayBaseC));
    }

    /// <summary>Daily extraterrestrial radiation Ra (FAO-56 eqs. 21–25), MJ m⁻² day⁻¹, ≥ 0.</summary>
    public static double ExtraterrestrialRadiation(double latitude, int dayOfYear)
    {
        var phi = latitude * Math.PI / 180;
        var dr = 1 + 0.033 * Math.Cos(2 * Math.PI * dayOfYear / 365);
        var delta = 0.409 * Math.Sin(2 * Math.PI * dayOfYear / 365 - 1.39);
        var ws = Math.Acos(Math.Clamp(-Math.Tan(phi) * Math.Tan(delta), -1, 1));
        var ra = 24 * 60 / Math.PI * SolarConstant * dr * (ws * Math.Sin(phi) * Math.Sin(delta) + Math.Cos(phi) * Math.Cos(delta) * Math.Sin(ws));
        return Math.Max(0, ra);
    }

    /// <summary>Hargreaves–Samani ET₀ (FAO-56 eq. 52), mm/day (0.1), ≥ 0.</summary>
    public static double HargreavesET0(double minC, double maxC, double latitude, int dayOfYear)
    {
        var ra = MjToMm * ExtraterrestrialRadiation(latitude, dayOfYear);
        var spread = Math.Max(0, maxC - minC);
        var mean = (minC + maxC) / 2;
        return Math.Round(Math.Max(0, 0.0023 * (mean + 17.8) * Math.Sqrt(spread) * ra), 1, MidpointRounding.AwayFromZero);
    }
}
