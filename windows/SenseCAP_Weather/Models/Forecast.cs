using System.Globalization;
using System.Text.RegularExpressions;
using SenseCAP_Weather.Formatting;

namespace SenseCAP_Weather.Models;

/// <summary>
/// shortForecast keyword -> icon key — mirrors _ICON_KEYWORDS/_condition_icon()
/// in apache/cgi-bin/_forecast.py, mapped onto emoji instead of the web
/// version's hand-drawn SVGs (same approach as MeasurementInfo/_measurements.py).
/// </summary>
public enum WeatherIconKey
{
    Storm,
    Snow,
    Rain,
    Fog,
    Cloud,
    CloudMoon,
    CloudSun,
    Sun,
    Moon,
}

/// <summary>Extension helpers for <see cref="WeatherIconKey"/>.</summary>
public static partial class WeatherIconKeyExtensions
{
    /// <summary>Emoji glyph rendered for this icon key.</summary>
    public static string Icon(this WeatherIconKey key) => key switch
    {
        WeatherIconKey.Storm => "⛈️",
        WeatherIconKey.Snow => "🌨️",
        WeatherIconKey.Rain => "🌧️",
        WeatherIconKey.Fog => "🌫️",
        WeatherIconKey.Cloud => "☁️",
        WeatherIconKey.CloudMoon => "☁️🌙",
        WeatherIconKey.CloudSun => "🌤️",
        WeatherIconKey.Sun => "☀️",
        WeatherIconKey.Moon => "🌙",
        _ => throw new ArgumentOutOfRangeException(nameof(key)),
    };

    /// <summary>
    /// Checked in order; first keyword match wins — same order/logic as
    /// _ICON_KEYWORDS/_condition_icon() in _forecast.py.
    /// </summary>
    /// <param name="shortForecast">NWS's free-text summary for a forecast period (e.g. "Chance Showers And Thunderstorms").</param>
    /// <param name="isDaytime">Whether this period is a daytime period, per NWS's own <c>isDaytime</c> flag; used to pick between the day and night variant of an icon when the condition text itself doesn't disambiguate.</param>
    /// <returns>The matching <see cref="WeatherIconKey"/>.</returns>
    public static WeatherIconKey ForCondition(string shortForecast, bool isDaytime)
    {
        var text = shortForecast.ToLowerInvariant();
        bool Matches(params string[] keywords) => keywords.Any(text.Contains);

        if (Matches("thunderstorm", "tstorm")) return WeatherIconKey.Storm;
        if (Matches("snow", "sleet", "flurries", "blizzard", "ice")) return WeatherIconKey.Snow;
        if (Matches("rain", "showers", "drizzle")) return WeatherIconKey.Rain;
        if (Matches("fog", "haze", "mist", "smoke")) return WeatherIconKey.Fog;
        if (text.Contains("cloudy") || text.Contains("overcast")) return isDaytime ? WeatherIconKey.Cloud : WeatherIconKey.CloudMoon;
        if (text.Contains("partly") || text.Contains("mostly sunny") || text.Contains("mostly clear"))
        {
            return isDaytime ? WeatherIconKey.CloudSun : WeatherIconKey.CloudMoon;
        }
        return isDaytime ? WeatherIconKey.Sun : WeatherIconKey.Moon;
    }

    /// <summary>
    /// WMO weather-code -> icon key, for Open-Meteo's forecast API
    /// (Networking/OpenMeteoForecastClient.cs, Networking/NWSClient.cs's
    /// fallback for locations outside NWS's US-only coverage — see
    /// NWSClient's doc comment). Open-Meteo has no free-text shortForecast
    /// the way NWS does, just this numeric vocabulary
    /// (https://open-meteo.com/en/docs's "WMO Weather interpretation codes"
    /// table), so this is a parallel mapping to <see cref="ForCondition"/>
    /// above rather than a reuse of it.
    /// </summary>
    /// <param name="code">The WMO weather interpretation code reported by Open-Meteo.</param>
    /// <param name="isDaytime">Whether this period is daytime; used to pick between the day and night variant of an icon for clear/partly-cloudy codes.</param>
    /// <returns>The matching <see cref="WeatherIconKey"/>.</returns>
    public static WeatherIconKey ForWMOCode(int code, bool isDaytime) => code switch
    {
        95 or 96 or 99 => WeatherIconKey.Storm,
        71 or 73 or 75 or 77 or 85 or 86 => WeatherIconKey.Snow,
        51 or 53 or 55 or 56 or 57 or 61 or 63 or 65 or 66 or 67 or 80 or 81 or 82 => WeatherIconKey.Rain,
        45 or 48 => WeatherIconKey.Fog,
        3 => isDaytime ? WeatherIconKey.Cloud : WeatherIconKey.CloudMoon,
        2 => isDaytime ? WeatherIconKey.CloudSun : WeatherIconKey.CloudMoon,
        _ => isDaytime ? WeatherIconKey.Sun : WeatherIconKey.Moon, // 0 (clear), 1 (mainly clear), and any unrecognized code
    };
}

/// <summary>
/// Converts a forecast's temperature/wind values (always °F/mph — see
/// <see cref="HourlyForecastPeriod"/>/<see cref="DailyForecastPeriod"/>
/// below) to the caller's chosen display units at render time, mirroring
/// apache/cgi-bin/_forecast.py's <c>_convert_forecast_temperature()</c>/
/// <c>_convert_wind_text()</c>. Kept as a standalone, testable type (rather
/// than private helpers inside Views/ForecastCards.xaml.cs) the same way
/// ReadingFormatter/UnitConversion are.
///
/// Conversion happens here, at render time, rather than baked into
/// <see cref="HourlyForecastPeriod"/>/<see cref="DailyForecastPeriod"/> at
/// fetch time the way apache/'s Python does it — so changing a unit
/// preference while a forecast screen is already showing updates it
/// immediately, with no re-fetch, the same reasoning as TileControl/
/// HistoryChartWindow's own render-time conversion.
/// </summary>
public static partial class ForecastUnitConversion
{
    /// <summary>
    /// Converts one forecast temperature to the caller's chosen TemperatureUnit.
    ///
    /// Both NWSClient and OpenMeteoForecastClient always report °F (see
    /// <see cref="HourlyForecastPeriod"/>/<see cref="DailyForecastPeriod"/>'s
    /// <c>Unit</c> doc comments below), so <paramref name="nwsUnit"/> is
    /// really only ever "F" in practice — the "C" branch exists
    /// defensively, mirroring how _forecast.py's own converter handles
    /// NWS's technically-either-unit schema.
    /// </summary>
    /// <param name="value">Raw temperature in <paramref name="nwsUnit"/>, or null.</param>
    /// <param name="nwsUnit">The period's own unit letter ("F" or "C").</param>
    /// <param name="unit">The caller's chosen TemperatureUnit.</param>
    /// <returns>The converted value, rounded to the nearest whole degree (matching NWS's own no-decimal style), or null if <paramref name="value"/> is null.</returns>
    public static int? ConvertTemperature(int? value, string nwsUnit, TemperatureUnit unit)
    {
        if (value is not { } raw)
        {
            return null;
        }
        var celsius = string.Equals(nwsUnit, "C", StringComparison.OrdinalIgnoreCase)
            ? raw
            : UnitConversion.FahrenheitToCelsius(raw);
        return (int)Math.Round(unit.Convert(celsius), MidpointRounding.AwayFromZero);
    }

    [GeneratedRegex(@"\d+(?:\.\d+)?")]
    private static partial Regex NumberPattern();

    [GeneratedRegex("mph", RegexOptions.IgnoreCase)]
    private static partial Regex MphPattern();

    /// <summary>
    /// Converts an NWS/Open-Meteo wind-speed/gust text string to the
    /// caller's chosen SpeedUnit, preserving its "X mph"/"X to Y mph" shape.
    ///
    /// Both clients always report mph as free text — not a clean number the
    /// way SenseCAP's own wind readings are — so this regex-matches each
    /// number, converts it via <see cref="UnitConversion.MphToMps"/> +
    /// <c>SpeedUnit.Convert(metersPerSecond:)</c>, and rebuilds the same
    /// shape with the new numbers/unit suffix.
    /// </summary>
    /// <param name="text">NWS/Open-Meteo's own wind-speed/gust text (e.g. "10 mph"), or null.</param>
    /// <param name="unit">The caller's chosen SpeedUnit.</param>
    /// <returns>The converted text, or <paramref name="text"/> unchanged if it's null or <paramref name="unit"/> is <see cref="SpeedUnit.Mph"/> — already what's reported, so converting mph -> m/s -> mph would just be a lossy round-trip of numbers that were already correct.</returns>
    public static string? ConvertWindText(string? text, SpeedUnit unit)
    {
        if (text == null || unit == SpeedUnit.Mph)
        {
            return text;
        }
        var convertedNumbers = NumberPattern().Replace(text, match =>
        {
            if (!double.TryParse(match.Value, NumberStyles.Float, CultureInfo.InvariantCulture, out var mph))
            {
                return match.Value;
            }
            var converted = unit.Convert(UnitConversion.MphToMps(mph));
            return ((long)Math.Round(converted, MidpointRounding.AwayFromZero)).ToString(CultureInfo.InvariantCulture);
        });
        return MphPattern().Replace(convertedNumbers, unit.Symbol());
    }
}

/// <summary>One hourly forecast period from the National Weather Service — mirrors get_hourly_forecast() in apache/cgi-bin/_forecast.py.</summary>
/// <param name="Time">Start time of this hourly period.</param>
/// <param name="Temperature">Forecast temperature for this period, or null if NWS didn't report one.</param>
/// <param name="Unit">Temperature unit ("F" or "C") for <paramref name="Temperature"/>.</param>
/// <param name="IconKey">Icon to display for this period's conditions.</param>
/// <param name="ShortForecast">NWS's free-text condition summary (e.g. "Sunny").</param>
/// <param name="Pop">Probability of precipitation, percent, or null if not reported.</param>
/// <param name="WindSpeed">Sustained wind speed, as free text (e.g. "10 mph" or "10 to 15 mph"), or null if not reported.</param>
/// <param name="WindDirection">Wind direction as a 16-point compass label (e.g. "NW"), or null if not reported.</param>
/// <param name="WindGust">Peak wind gust, as free text (e.g. "20 mph"), or null if NWS didn't report a gust for this period (typically: gusts weren't notably higher than the sustained speed above).</param>
public sealed record HourlyForecastPeriod(
    DateTimeOffset Time, int? Temperature, string Unit, WeatherIconKey IconKey, string ShortForecast,
    int? Pop, string? WindSpeed, string? WindDirection, string? WindGust);

/// <summary>One daily forecast entry — one calendar day, pairing NWS's day/night periods — mirrors get_daily_forecast() in apache/cgi-bin/_forecast.py.</summary>
/// <param name="Date">The calendar date this entry represents.</param>
/// <param name="High">Forecast high temperature, or null if the day-period wasn't reported.</param>
/// <param name="Low">Forecast low temperature, or null if the night-period wasn't reported.</param>
/// <param name="Unit">Temperature unit ("F" or "C") for <paramref name="High"/>/<paramref name="Low"/>.</param>
/// <param name="IconKey">Icon to display for this day's conditions.</param>
/// <param name="ShortForecast">NWS's free-text condition summary (e.g. "Sunny").</param>
/// <param name="WindSpeed">Sustained wind speed, as free text (e.g. "10 mph" or "10 to 15 mph"), or null if not reported.</param>
/// <param name="WindDirection">Wind direction as a 16-point compass label (e.g. "NW"), or null if not reported.</param>
/// <param name="WindGust">Peak wind gust, as free text (e.g. "20 mph"), or null if NWS didn't report a gust for this period.</param>
public sealed record DailyForecastPeriod(
    DateTimeOffset Date, int? High, int? Low, string Unit, WeatherIconKey IconKey, string ShortForecast,
    string? WindSpeed, string? WindDirection, string? WindGust);
