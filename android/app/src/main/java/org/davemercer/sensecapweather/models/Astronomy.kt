package org.davemercer.sensecapweather.models

import androidx.annotation.StringRes
import org.davemercer.sensecapweather.R
import java.time.Instant
import java.time.ZoneId
import kotlin.math.PI
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.tan

/**
 * Sun & Moon card maths — a port of ios/SenseCAP_Weather/Models/Astronomy.swift: the Astronomical
 * Almanac's low-precision Sun and Moon series (rise/set within a minute or two). Rise and set come
 * from sampling the altitude every 10 minutes across the local day and bisecting each crossing.
 */
object Astronomy {
    /** Julian Day of J2000.0. */
    private const val J2000 = 2451545.0

    /** Julian Day of the Unix epoch. */
    private const val UNIX_EPOCH_JD = 2440587.5

    /** Sun's altitude at rise/set: refraction plus semi-diameter, degrees. */
    private const val SUN_HORIZON_DEGREES = -0.833

    /** Altitude sampling step, seconds (10 minutes). */
    private const val SAMPLE_STEP_SECONDS = 600.0

    /** Bisection steps per crossing (10 min / 2^5 ≈ 19 s). */
    private const val BISECT_STEPS = 5

    /** Phase names by eighth of the cycle, starting at New Moon. */
    private val PHASE_NAMES = listOf(
        R.string.phase_new_moon, R.string.phase_waxing_crescent, R.string.phase_first_quarter, R.string.phase_waxing_gibbous,
        R.string.phase_full_moon, R.string.phase_waning_gibbous, R.string.phase_last_quarter, R.string.phase_waning_crescent,
    )

    /**
     * One body's rise and set within a local day.
     * @property rise/set the first crossing of each kind, or null.
     * @property upAllDay no crossing and above the horizon all day; [downAllDay] likewise below.
     */
    data class RiseSet(val rise: Instant?, val set: Instant?, val upAllDay: Boolean, val downAllDay: Boolean)

    /**
     * The moon's phase.
     * @property elongation Moon minus Sun ecliptic longitude, 0…360° (0 new, 180 full).
     * @property illumination lit fraction 0…1.
     * @property nameRes the phase name.
     * @property waxing true before full moon.
     */
    data class MoonPhase(val elongation: Double, val illumination: Double, @StringRes val nameRes: Int, val waxing: Boolean)

    /**
     * Everything the Sun & Moon card shows.
     * @property dayLengthSeconds rise to set; 86,400 up all day; 0 down all day; null otherwise.
     */
    data class DaySummary(
        val sun: RiseSet,
        val moon: RiseSet,
        val dayLengthSeconds: Long?,
        val phase: MoonPhase,
        val nextFull: Instant,
        val nextNew: Instant,
    )

    /** Julian Day for Unix seconds. */
    private fun julianDay(epochSeconds: Double) = epochSeconds / 86400 + UNIX_EPOCH_JD

    /** Wraps degrees into 0…360. */
    private fun norm360(degrees: Double): Double = (degrees % 360).let { if (it < 0) it + 360 else it }
    /** @return the sine of [d] degrees, −1…1. */
    private fun sinD(d: Double) = sin(d * PI / 180)

    /** @return the cosine of [d] degrees, −1…1. */
    private fun cosD(d: Double) = cos(d * PI / 180)

    /** The Sun's apparent ecliptic longitude, degrees. */
    private fun sunEclipticLongitude(jd: Double): Double {
        val n = jd - J2000
        val meanLongitude = 280.460 + 0.9856474 * n
        val meanAnomaly = 357.528 + 0.9856003 * n
        return norm360(meanLongitude + 1.915 * sinD(meanAnomaly) + 0.020 * sinD(2 * meanAnomaly))
    }

    /** The Moon's ecliptic (longitude, latitude, horizontal parallax), degrees. */
    private fun moonEcliptic(jd: Double): Triple<Double, Double, Double> {
        val t = (jd - J2000) / 36525
        val longitude = 218.32 + 481267.881 * t +
            6.29 * sinD(135.0 + 477198.87 * t) - 1.27 * sinD(259.3 - 413335.36 * t) +
            0.66 * sinD(235.7 + 890534.22 * t) + 0.21 * sinD(269.9 + 954397.74 * t) -
            0.19 * sinD(357.5 + 35999.05 * t) - 0.11 * sinD(186.5 + 966404.03 * t)
        val latitude = 5.13 * sinD(93.3 + 483202.02 * t) + 0.28 * sinD(228.2 + 960400.89 * t) -
            0.28 * sinD(318.3 + 6003.15 * t) - 0.17 * sinD(217.6 - 407332.21 * t)
        val parallax = 0.9508 + 0.0518 * cosD(135.0 + 477198.87 * t) + 0.0095 * cosD(259.3 - 413335.36 * t) +
            0.0078 * cosD(235.7 + 890534.22 * t) + 0.0028 * cosD(269.9 + 954397.74 * t)
        return Triple(norm360(longitude), latitude, parallax)
    }

    /** Ecliptic → equatorial (right ascension, declination), degrees. */
    private fun equatorial(longitude: Double, latitude: Double, jd: Double): Pair<Double, Double> {
        val eps = 23.439 - 0.0000004 * (jd - J2000)
        val ra = atan2(sinD(longitude) * cosD(eps) - tan(latitude * PI / 180) * sinD(eps), cosD(longitude)) * 180 / PI
        val dec = asin(sinD(latitude) * cosD(eps) + cosD(latitude) * sinD(eps) * sinD(longitude)) * 180 / PI
        return norm360(ra) to dec
    }

    /** Altitude above the horizon of (ra, dec) seen from (lat, lon), degrees. */
    private fun altitude(ra: Double, dec: Double, jd: Double, lat: Double, lon: Double): Double {
        val gmst = norm360(280.46061837 + 360.98564736629 * (jd - J2000))
        val s = sinD(lat) * sinD(dec) + cosD(lat) * cosD(dec) * cosD(gmst + lon - ra)
        return asin(max(-1.0, min(1.0, s))) * 180 / PI
    }

    /** The Sun's altitude above its rise/set altitude at Unix time [t] (> 0 means up). */
    private fun sunAboveHorizon(t: Double, lat: Double, lon: Double): Double {
        val jd = julianDay(t)
        val (ra, dec) = equatorial(sunEclipticLongitude(jd), 0.0, jd)
        return altitude(ra, dec, jd, lat, lon) - SUN_HORIZON_DEGREES
    }

    /** The Moon's altitude above its rise/set altitude (parallax-corrected) at Unix time [t]. */
    private fun moonAboveHorizon(t: Double, lat: Double, lon: Double): Double {
        val jd = julianDay(t)
        val (longitude, latitude, parallax) = moonEcliptic(jd)
        val (ra, dec) = equatorial(longitude, latitude, jd)
        return altitude(ra, dec, jd, lat, lon) - (0.7275 * parallax - 0.5667)
    }

    /** Narrows a crossing between [t0] and [t1] by bisection. */
    private fun bisect(fn: (Double) -> Double, t0: Double, t1: Double, rising: Boolean): Double {
        var a = t0
        var b = t1
        repeat(BISECT_STEPS) {
            val mid = (a + b) / 2
            if ((fn(mid) > 0) == rising) b = mid else a = mid
        }
        return (a + b) / 2
    }

    /** First rise and set of [fn] between Unix times [start] and [end]. */
    private fun riseSet(fn: (Double) -> Double, start: Double, end: Double): RiseSet {
        var rise: Double? = null
        var setting: Double? = null
        var tPrev = start
        var abovePrev = fn(start) > 0
        var seenAbove = abovePrev
        var t = start
        while (t < end) {
            t = min(t + SAMPLE_STEP_SECONDS, end)
            val above = fn(t) > 0
            seenAbove = seenAbove || above
            if (above && !abovePrev && rise == null) rise = bisect(fn, tPrev, t, true)
            else if (abovePrev && !above && setting == null) setting = bisect(fn, tPrev, t, false)
            tPrev = t
            abovePrev = above
        }
        val none = rise == null && setting == null
        return RiseSet(rise?.let(::instant), setting?.let(::instant), none && seenAbove, none && !seenAbove)
    }

    /** Unix seconds (fractional) → Instant. */
    private fun instant(seconds: Double): Instant = Instant.ofEpochMilli((seconds * 1000).toLong())

    /**
     * @param time the moment.
     * @return the moon's phase then.
     */
    fun moonPhase(time: Instant): MoonPhase {
        val jd = julianDay(time.toEpochMilli() / 1000.0)
        val elongation = norm360(moonEcliptic(jd).first - sunEclipticLongitude(jd))
        val index = (norm360(elongation + 22.5) / 45).toInt() % 8
        return MoonPhase(elongation, (1 - cosD(elongation)) / 2, PHASE_NAMES[index], elongation < 180)
    }

    /**
     * The next time the elongation reaches a target (0 new, 180 full), searched in 6-hour steps up
     * to 35 days ahead and refined by bisection.
     * @param after search start.
     * @param targetElongation degrees, 0…360.
     * @return that time.
     */
    fun nextPhase(after: Instant, targetElongation: Double): Instant {
        fun offset(t: Double) = norm360(moonPhase(instant(t)).elongation - targetElongation + 180) - 180
        val step = 6 * 3600.0
        var t0 = after.toEpochMilli() / 1000.0
        var o0 = offset(t0)
        repeat((35 * 86400 / step).toInt()) {
            var t1 = t0 + step
            val o1 = offset(t1)
            if (o0 < 0 && o1 >= 0) {
                repeat(10) {
                    val mid = (t0 + t1) / 2
                    if (offset(mid) < 0) t0 = mid else t1 = mid
                }
                return instant((t0 + t1) / 2)
            }
            t0 = t1
            o0 = o1
        }
        return instant(t0)
    }

    /**
     * The Sun & Moon card for the local day containing [now].
     * @param latitude/longitude the station's position, degrees.
     * @param now the current time.
     * @param zone the zone the "day" is counted in (the device's).
     * @return the summary.
     */
    fun summary(latitude: Double, longitude: Double, now: Instant = Instant.now(), zone: ZoneId = ZoneId.systemDefault()): DaySummary {
        val startDate = now.atZone(zone).toLocalDate().atStartOfDay(zone)
        val start = startDate.toEpochSecond().toDouble()
        val end = startDate.plusDays(1).toEpochSecond().toDouble()
        val sun = riseSet({ sunAboveHorizon(it, latitude, longitude) }, start, end)
        val moon = riseSet({ moonAboveHorizon(it, latitude, longitude) }, start, end)
        val dayLength = when {
            sun.rise != null && sun.set != null && sun.set.isAfter(sun.rise) -> sun.set.epochSecond - sun.rise.epochSecond
            sun.upAllDay -> 86400L
            sun.downAllDay -> 0L
            else -> null
        }
        return DaySummary(sun, moon, dayLength, moonPhase(now), nextPhase(now, 180.0), nextPhase(now, 0.0))
    }
}
