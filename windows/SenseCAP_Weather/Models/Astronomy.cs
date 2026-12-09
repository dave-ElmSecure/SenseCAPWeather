using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Models;

/// <summary>
/// Sunrise/sunset, moonrise/moonset and moon phase for the station's
/// position, computed locally with the Astronomical Almanac's low-precision
/// solar and lunar series (about 0.01° for the Sun, 0.3° for the Moon, so
/// rise/set times land within a minute or two). Rise and set are found by
/// sampling altitude every <see cref="SampleStepSeconds"/> across the local
/// day and bisecting each horizon crossing, which handles days without a
/// moonrise/moonset and polar day/night. A line-for-line port of
/// apache/cgi-bin/_astronomy.py and Models/Astronomy.swift.
/// </summary>
public static class Astronomy
{
    /// <summary>Julian Day of the J2000.0 epoch (2000-01-01 12:00 TT). Fixed.</summary>
    public const double J2000 = 2451545.0;

    /// <summary>Julian Day of the Unix epoch (1970-01-01 00:00 UTC). Fixed.</summary>
    public const double UnixEpochJD = 2440587.5;

    /// <summary>Altitude of the Sun's centre at rise/set, degrees: −0.833° (34′ refraction plus 16′ semidiameter).</summary>
    public const double SunHorizonDegrees = -0.833;

    /// <summary>Spacing of the altitude samples, seconds: 10 minutes.</summary>
    public const double SampleStepSeconds = 600;

    /// <summary>Bisection rounds per crossing: 5 rounds of 600 s leaves ~19 s of uncertainty.</summary>
    public const int BisectSteps = 5;

    /// <summary>The eight moon-phase names, each a 45° slice of elongation centred on 0°, 45°, 90°, ….</summary>
    public static readonly string[] PhaseNames =
    [
        Loc.T("New Moon"), Loc.T("Waxing Crescent"), Loc.T("First Quarter"), Loc.T("Waxing Gibbous"),
        Loc.T("Full Moon"), Loc.T("Waning Gibbous"), Loc.T("Last Quarter"), Loc.T("Waning Crescent"),
    ];

    /// <summary>One body's first rise and set within a day; both null with a flag saying which way it's stuck when neither happens.</summary>
    public sealed record RiseSet(DateTimeOffset? Rise, DateTimeOffset? Set, bool UpAllDay, bool DownAllDay);

    /// <summary>The Moon's phase: elongation [0, 360) east of the Sun (0 new, 180 full), fraction lit 0–1, name, waxing.</summary>
    public sealed record MoonPhase(double Elongation, double Illumination, string Name, bool Waxing);

    /// <summary>Everything the Sun &amp; Moon card shows; DayLengthSeconds is 86400 for polar day, 0 for polar night, null if only one event happens.</summary>
    public sealed record DaySummary(RiseSet Sun, RiseSet Moon, double? DayLengthSeconds, MoonPhase Phase,
                                    DateTimeOffset NextFull, DateTimeOffset NextNew);

    /// <summary>Unix seconds to a Julian Day.</summary>
    public static double JulianDay(double epochSeconds) => epochSeconds / 86400 + UnixEpochJD;

    /// <summary>Wraps an angle into [0, 360).</summary>
    private static double Norm360(double degrees)
    {
        var r = degrees % 360;
        return r < 0 ? r + 360 : r;
    }

    private static double SinD(double d) => Math.Sin(d * Math.PI / 180);

    private static double CosD(double d) => Math.Cos(d * Math.PI / 180);

    /// <summary>The Sun's apparent ecliptic longitude, degrees [0, 360).</summary>
    public static double SunEclipticLongitude(double jd)
    {
        var n = jd - J2000;
        var meanLongitude = 280.460 + 0.9856474 * n;
        var meanAnomaly = 357.528 + 0.9856003 * n;
        return Norm360(meanLongitude + 1.915 * SinD(meanAnomaly) + 0.020 * SinD(2 * meanAnomaly));
    }

    /// <summary>The Moon's ecliptic longitude [0, 360), latitude (±5.3°) and horizontal parallax (~0.9°–1.0°), degrees.</summary>
    public static (double Longitude, double Latitude, double Parallax) MoonEcliptic(double jd)
    {
        var t = (jd - J2000) / 36525;
        var longitude = 218.32 + 481267.881 * t
            + 6.29 * SinD(135.0 + 477198.87 * t)
            - 1.27 * SinD(259.3 - 413335.36 * t)
            + 0.66 * SinD(235.7 + 890534.22 * t)
            + 0.21 * SinD(269.9 + 954397.74 * t)
            - 0.19 * SinD(357.5 + 35999.05 * t)
            - 0.11 * SinD(186.5 + 966404.03 * t);
        var latitude = 5.13 * SinD(93.3 + 483202.02 * t)
            + 0.28 * SinD(228.2 + 960400.89 * t)
            - 0.28 * SinD(318.3 + 6003.15 * t)
            - 0.17 * SinD(217.6 - 407332.21 * t);
        var parallax = 0.9508
            + 0.0518 * CosD(135.0 + 477198.87 * t)
            + 0.0095 * CosD(259.3 - 413335.36 * t)
            + 0.0078 * CosD(235.7 + 890534.22 * t)
            + 0.0028 * CosD(269.9 + 954397.74 * t);
        return (Norm360(longitude), latitude, parallax);
    }

    /// <summary>Ecliptic to equatorial: right ascension [0, 360) and declination, degrees.</summary>
    public static (double Ra, double Dec) Equatorial(double longitude, double latitude, double jd)
    {
        var eps = 23.439 - 0.0000004 * (jd - J2000);
        var ra = Math.Atan2(SinD(longitude) * CosD(eps) - Math.Tan(latitude * Math.PI / 180) * SinD(eps), CosD(longitude)) * 180 / Math.PI;
        var dec = Math.Asin(SinD(latitude) * CosD(eps) + CosD(latitude) * SinD(eps) * SinD(longitude)) * 180 / Math.PI;
        return (Norm360(ra), dec);
    }

    /// <summary>A body's geocentric altitude, degrees, for an observer at lat (°N) / lon (°E).</summary>
    public static double Altitude(double ra, double dec, double jd, double lat, double lon)
    {
        var gmst = Norm360(280.46061837 + 360.98564736629 * (jd - J2000));
        var hourAngle = gmst + lon - ra;
        var s = SinD(lat) * SinD(dec) + CosD(lat) * CosD(dec) * CosD(hourAngle);
        return Math.Asin(Math.Clamp(s, -1, 1)) * 180 / Math.PI;
    }

    /// <summary>Degrees the Sun's centre is above its rise/set altitude (positive while up).</summary>
    public static double SunAboveHorizon(double t, double lat, double lon)
    {
        var jd = JulianDay(t);
        var (ra, dec) = Equatorial(SunEclipticLongitude(jd), 0, jd);
        return Altitude(ra, dec, jd, lat, lon) - SunHorizonDegrees;
    }

    /// <summary>Degrees the Moon is above its rise/set altitude (0.7275 × parallax − 0.5667°), positive while up.</summary>
    public static double MoonAboveHorizon(double t, double lat, double lon)
    {
        var jd = JulianDay(t);
        var (longitude, latitude, parallax) = MoonEcliptic(jd);
        var (ra, dec) = Equatorial(longitude, latitude, jd);
        return Altitude(ra, dec, jd, lat, lon) - (0.7275 * parallax - 0.5667);
    }

    /// <summary>Narrows a horizon crossing bracketed by [t0, t1] (Unix seconds); rising = − to +.</summary>
    private static double Bisect(Func<double, double> fn, double t0, double t1, bool rising)
    {
        for (var i = 0; i < BisectSteps; i++)
        {
            var mid = (t0 + t1) / 2;
            if (fn(mid) > 0 == rising)
            {
                t1 = mid;
            }
            else
            {
                t0 = mid;
            }
        }
        return (t0 + t1) / 2;
    }

    /// <summary>The first rise and set of a body between start and end (Unix seconds).</summary>
    public static RiseSet FindRiseSet(Func<double, double> fn, double start, double end)
    {
        double? rise = null, setting = null;
        var tPrev = start;
        var abovePrev = fn(start) > 0;
        var seenAbove = abovePrev;
        var t = start;
        while (t < end)
        {
            t = Math.Min(t + SampleStepSeconds, end);
            var above = fn(t) > 0;
            seenAbove = seenAbove || above;
            if (above && !abovePrev && rise == null)
            {
                rise = Bisect(fn, tPrev, t, rising: true);
            }
            else if (abovePrev && !above && setting == null)
            {
                setting = Bisect(fn, tPrev, t, rising: false);
            }
            tPrev = t;
            abovePrev = above;
        }
        var none = rise == null && setting == null;
        return new RiseSet(
            rise is { } r ? DateTimeOffset.FromUnixTimeMilliseconds((long)(r * 1000)) : null,
            setting is { } s ? DateTimeOffset.FromUnixTimeMilliseconds((long)(s * 1000)) : null,
            none && seenAbove, none && !seenAbove);
    }

    /// <summary>The Moon's phase at a moment.</summary>
    public static MoonPhase PhaseAt(DateTimeOffset moment)
    {
        var jd = JulianDay(moment.ToUnixTimeMilliseconds() / 1000.0);
        var elongation = Norm360(MoonEcliptic(jd).Longitude - SunEclipticLongitude(jd));
        var index = (int)(Norm360(elongation + 22.5) / 45) % 8;
        return new MoonPhase(elongation, (1 - CosD(elongation)) / 2, PhaseNames[index], elongation < 180);
    }

    /// <summary>When the Moon next reaches an elongation (180 full, 0 new): 6-hour steps, then bisection.</summary>
    public static DateTimeOffset NextPhase(DateTimeOffset after, double targetElongation)
    {
        double Offset(double t) =>
            Norm360(PhaseAt(DateTimeOffset.FromUnixTimeMilliseconds((long)(t * 1000))).Elongation - targetElongation + 180) - 180;

        const double step = 6 * 3600;
        var t0 = after.ToUnixTimeMilliseconds() / 1000.0;
        var o0 = Offset(t0);
        for (var i = 0; i < (int)(35 * 86400 / step); i++)
        {
            var t1 = t0 + step;
            var o1 = Offset(t1);
            if (o0 < 0 && o1 >= 0)
            {
                for (var j = 0; j < 10; j++)
                {
                    var mid = (t0 + t1) / 2;
                    if (Offset(mid) < 0)
                    {
                        t0 = mid;
                    }
                    else
                    {
                        t1 = mid;
                    }
                }
                return DateTimeOffset.FromUnixTimeMilliseconds((long)((t0 + t1) / 2 * 1000));
            }
            t0 = t1;
            o0 = o1;
        }
        return DateTimeOffset.FromUnixTimeMilliseconds((long)(t0 * 1000));
    }

    /// <summary>Everything the Sun &amp; Moon card shows, for the local day (in <paramref name="zone"/>) containing <paramref name="now"/>.</summary>
    /// <param name="latitude">Degrees north.</param>
    /// <param name="longitude">Degrees east.</param>
    /// <param name="now">The moment.</param>
    /// <param name="zone">Time zone defining the local day; defaults to the machine's.</param>
    public static DaySummary Summary(double latitude, double longitude, DateTimeOffset now, TimeZoneInfo? zone = null)
    {
        zone ??= TimeZoneInfo.Local;
        var local = TimeZoneInfo.ConvertTime(now, zone);
        var midnight = local.Date;
        var startOffset = zone.GetUtcOffset(midnight);
        var start = new DateTimeOffset(midnight, startOffset).ToUnixTimeMilliseconds() / 1000.0;
        var nextMidnight = midnight.AddDays(1);
        var end = new DateTimeOffset(nextMidnight, zone.GetUtcOffset(nextMidnight)).ToUnixTimeMilliseconds() / 1000.0;
        var sun = FindRiseSet(t => SunAboveHorizon(t, latitude, longitude), start, end);
        var moon = FindRiseSet(t => MoonAboveHorizon(t, latitude, longitude), start, end);
        double? dayLength = null;
        if (sun.Rise is { } rise && sun.Set is { } set && set > rise)
        {
            dayLength = (set - rise).TotalSeconds;
        }
        else if (sun.UpAllDay)
        {
            dayLength = 86400;
        }
        else if (sun.DownAllDay)
        {
            dayLength = 0;
        }
        return new DaySummary(sun, moon, dayLength, PhaseAt(now), NextPhase(now, 180), NextPhase(now, 0));
    }
}
