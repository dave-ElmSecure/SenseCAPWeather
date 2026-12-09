import Foundation

/// Sunrise/sunset, moonrise/moonset and moon phase for the station's
/// position, computed locally (no web service) with the Astronomical
/// Almanac's low-precision solar and lunar series — about 0.01° for the Sun
/// and 0.3° for the Moon, so rise/set times land within a minute or two.
/// Rise and set are found by sampling altitude every `sampleStepSeconds`
/// across the local day and bisecting each horizon crossing, which handles
/// days without a moonrise/moonset and polar day/night. A line-for-line port
/// of apache/cgi-bin/_astronomy.py.
enum Astronomy {
    /// Julian Day of the J2000.0 epoch (2000-01-01 12:00 TT). Fixed.
    static let j2000 = 2451545.0

    /// Julian Day of the Unix epoch (1970-01-01 00:00 UTC). Fixed.
    static let unixEpochJD = 2440587.5

    /// Altitude of the Sun's centre at rise/set, degrees: −0.833° (34′ of
    /// refraction plus the 16′ semidiameter), the standard almanac value.
    static let sunHorizonDegrees = -0.833

    /// Spacing of the altitude samples, seconds: 10 minutes (145 a day).
    static let sampleStepSeconds: TimeInterval = 600

    /// Bisection rounds per crossing: 5 rounds of a 600 s bracket leaves
    /// ~19 s of uncertainty, under the 1-minute display precision.
    static let bisectSteps = 5

    /// The eight moon-phase names, each covering a 45° slice of elongation
    /// centred on 0°, 45°, 90°, … (so "Full Moon" spans 157.5°–202.5°),
    /// translated into the user's language (see Localizable.xcstrings).
    static let phaseNames = [
        String(localized: "New Moon"), String(localized: "Waxing Crescent"),
        String(localized: "First Quarter"), String(localized: "Waxing Gibbous"),
        String(localized: "Full Moon"), String(localized: "Waning Gibbous"),
        String(localized: "Last Quarter"), String(localized: "Waning Crescent"),
    ]

    /// One body's rise and set within a day.
    struct RiseSet: Equatable {
        /// The first rise in the window, or nil if it doesn't rise.
        var rise: Date?
        /// The first set in the window, or nil if it doesn't set.
        var set: Date?
        /// Neither event happened and the body was above the horizon.
        var upAllDay: Bool
        /// Neither event happened and the body stayed below the horizon.
        var downAllDay: Bool
    }

    /// The Moon's phase at a moment.
    struct MoonPhase: Equatable {
        /// Degrees east of the Sun, [0, 360): 0 new, 180 full.
        var elongation: Double
        /// Fraction of the disc lit, 0–1.
        var illumination: Double
        /// One of `phaseNames`.
        var name: String
        /// True from new to full (elongation < 180).
        var waxing: Bool
    }

    /// Everything the Sun & Moon card shows for one local day.
    struct DaySummary: Equatable {
        /// Sunrise/sunset.
        var sun: RiseSet
        /// Moonrise/moonset.
        var moon: RiseSet
        /// Seconds from sunrise to sunset; 86400 for polar day, 0 for polar
        /// night, nil if only one of the two happens today.
        var dayLengthSeconds: TimeInterval?
        /// The phase at the moment the summary was computed for.
        var phase: MoonPhase
        /// The next full moon.
        var nextFull: Date
        /// The next new moon.
        var nextNew: Date
    }

    /// Unix seconds to a Julian Day.
    static func julianDay(_ epochSeconds: TimeInterval) -> Double {
        epochSeconds / 86400 + unixEpochJD
    }

    /// Wraps an angle into [0, 360).
    private static func norm360(_ degrees: Double) -> Double {
        let r = degrees.truncatingRemainder(dividingBy: 360)
        return r < 0 ? r + 360 : r
    }

    /// sin() of degrees.
    private static func sinD(_ d: Double) -> Double { sin(d * .pi / 180) }

    /// cos() of degrees.
    private static func cosD(_ d: Double) -> Double { cos(d * .pi / 180) }

    /// The Sun's apparent ecliptic longitude, degrees [0, 360).
    ///
    /// - Parameter jd: Julian Day.
    static func sunEclipticLongitude(_ jd: Double) -> Double {
        let n = jd - j2000
        let meanLongitude = 280.460 + 0.9856474 * n
        let meanAnomaly = 357.528 + 0.9856003 * n
        return norm360(meanLongitude + 1.915 * sinD(meanAnomaly) + 0.020 * sinD(2 * meanAnomaly))
    }

    /// The Moon's geocentric ecliptic longitude, latitude and horizontal
    /// parallax, degrees (Astronomical Almanac low-precision series).
    ///
    /// - Parameter jd: Julian Day.
    /// - Returns: Longitude [0, 360), latitude within ±5.3°, parallax ~0.9°–1.0°.
    static func moonEcliptic(_ jd: Double) -> (longitude: Double, latitude: Double, parallax: Double) {
        let t = (jd - j2000) / 36525
        let longitude = 218.32 + 481267.881 * t
            + 6.29 * sinD(135.0 + 477198.87 * t)
            - 1.27 * sinD(259.3 - 413335.36 * t)
            + 0.66 * sinD(235.7 + 890534.22 * t)
            + 0.21 * sinD(269.9 + 954397.74 * t)
            - 0.19 * sinD(357.5 + 35999.05 * t)
            - 0.11 * sinD(186.5 + 966404.03 * t)
        let latitude = 5.13 * sinD(93.3 + 483202.02 * t)
            + 0.28 * sinD(228.2 + 960400.89 * t)
            - 0.28 * sinD(318.3 + 6003.15 * t)
            - 0.17 * sinD(217.6 - 407332.21 * t)
        let parallax = 0.9508
            + 0.0518 * cosD(135.0 + 477198.87 * t)
            + 0.0095 * cosD(259.3 - 413335.36 * t)
            + 0.0078 * cosD(235.7 + 890534.22 * t)
            + 0.0028 * cosD(269.9 + 954397.74 * t)
        return (norm360(longitude), latitude, parallax)
    }

    /// Ecliptic to equatorial coordinates.
    ///
    /// - Returns: Right ascension [0, 360) and declination [−90, 90], degrees.
    static func equatorial(longitude: Double, latitude: Double, jd: Double) -> (ra: Double, dec: Double) {
        let eps = 23.439 - 0.0000004 * (jd - j2000)
        let ra = atan2(sinD(longitude) * cosD(eps) - tan(latitude * .pi / 180) * sinD(eps), cosD(longitude)) * 180 / .pi
        let dec = asin(sinD(latitude) * cosD(eps) + cosD(latitude) * sinD(eps) * sinD(longitude)) * 180 / .pi
        return (norm360(ra), dec)
    }

    /// A body's geocentric altitude, degrees [−90, 90].
    ///
    /// - Parameters:
    ///   - ra: Right ascension, degrees.
    ///   - dec: Declination, degrees.
    ///   - jd: Julian Day.
    ///   - lat: Observer latitude, degrees north.
    ///   - lon: Observer longitude, degrees east.
    static func altitude(ra: Double, dec: Double, jd: Double, lat: Double, lon: Double) -> Double {
        let gmst = norm360(280.46061837 + 360.98564736629 * (jd - j2000))
        let hourAngle = gmst + lon - ra
        let s = sinD(lat) * sinD(dec) + cosD(lat) * cosD(dec) * cosD(hourAngle)
        return asin(Swift.max(-1, Swift.min(1, s))) * 180 / .pi
    }

    /// How far the Sun's centre is above its rise/set altitude, degrees
    /// (positive while it's up).
    static func sunAboveHorizon(_ t: TimeInterval, lat: Double, lon: Double) -> Double {
        let jd = julianDay(t)
        let eq = equatorial(longitude: sunEclipticLongitude(jd), latitude: 0, jd: jd)
        return altitude(ra: eq.ra, dec: eq.dec, jd: jd, lat: lat, lon: lon) - sunHorizonDegrees
    }

    /// How far the Moon is above its rise/set altitude (0.7275 × parallax −
    /// 0.5667°: parallax lowers it, refraction raises it, and the upper limb
    /// is what's seen to rise), degrees (positive while it's up).
    static func moonAboveHorizon(_ t: TimeInterval, lat: Double, lon: Double) -> Double {
        let jd = julianDay(t)
        let m = moonEcliptic(jd)
        let eq = equatorial(longitude: m.longitude, latitude: m.latitude, jd: jd)
        return altitude(ra: eq.ra, dec: eq.dec, jd: jd, lat: lat, lon: lon) - (0.7275 * m.parallax - 0.5667)
    }

    /// Narrows a horizon crossing bracketed by [t0, t1].
    ///
    /// - Parameters:
    ///   - fn: Altitude-above-horizon function of Unix time.
    ///   - rising: True for a rise (− to +), false for a set.
    /// - Returns: The crossing, Unix seconds.
    private static func bisect(_ fn: (TimeInterval) -> Double, _ t0: TimeInterval, _ t1: TimeInterval,
                               rising: Bool) -> TimeInterval {
        var a = t0, b = t1
        for _ in 0..<bisectSteps {
            let mid = (a + b) / 2
            if (fn(mid) > 0) == rising { b = mid } else { a = mid }
        }
        return (a + b) / 2
    }

    /// The first rise and set of a body between two moments.
    ///
    /// - Parameters:
    ///   - fn: Altitude-above-horizon function of Unix time.
    ///   - start: Window start (local midnight), Unix seconds.
    ///   - end: Window end (next local midnight), Unix seconds.
    static func riseSet(_ fn: (TimeInterval) -> Double, start: TimeInterval, end: TimeInterval) -> RiseSet {
        var rise: TimeInterval?
        var setting: TimeInterval?
        var tPrev = start
        var abovePrev = fn(start) > 0
        var seenAbove = abovePrev
        var t = start
        while t < end {
            t = Swift.min(t + sampleStepSeconds, end)
            let above = fn(t) > 0
            seenAbove = seenAbove || above
            if above && !abovePrev && rise == nil {
                rise = bisect(fn, tPrev, t, rising: true)
            } else if abovePrev && !above && setting == nil {
                setting = bisect(fn, tPrev, t, rising: false)
            }
            tPrev = t
            abovePrev = above
        }
        let none = rise == nil && setting == nil
        return RiseSet(rise: rise.map { Date(timeIntervalSince1970: $0) },
                       set: setting.map { Date(timeIntervalSince1970: $0) },
                       upAllDay: none && seenAbove, downAllDay: none && !seenAbove)
    }

    /// The Moon's phase at a moment.
    static func moonPhase(at date: Date) -> MoonPhase {
        let jd = julianDay(date.timeIntervalSince1970)
        let elongation = norm360(moonEcliptic(jd).longitude - sunEclipticLongitude(jd))
        let index = Int(norm360(elongation + 22.5) / 45) % 8
        return MoonPhase(elongation: elongation, illumination: (1 - cosD(elongation)) / 2,
                         name: phaseNames[index], waxing: elongation < 180)
    }

    /// When the Moon next reaches an elongation (180 full, 0 new): 6-hour
    /// steps until it passes the target, then bisection.
    static func nextPhase(after date: Date, targetElongation: Double) -> Date {
        func offset(_ t: TimeInterval) -> Double {
            let e = moonPhase(at: Date(timeIntervalSince1970: t)).elongation
            return norm360(e - targetElongation + 180) - 180
        }
        let step: TimeInterval = 6 * 3600
        var t0 = date.timeIntervalSince1970
        var o0 = offset(t0)
        for _ in 0..<Int(35 * 86400 / step) {
            var t1 = t0 + step
            let o1 = offset(t1)
            if o0 < 0 && o1 >= 0 {
                for _ in 0..<10 {
                    let mid = (t0 + t1) / 2
                    if offset(mid) < 0 { t0 = mid } else { t1 = mid }
                }
                return Date(timeIntervalSince1970: (t0 + t1) / 2)
            }
            t0 = t1
            o0 = o1
        }
        return Date(timeIntervalSince1970: t0)
    }

    /// Everything the Sun & Moon card shows, for the local day containing `now`.
    ///
    /// - Parameters:
    ///   - latitude: Degrees north.
    ///   - longitude: Degrees east.
    ///   - now: The moment (its local day is used for rise/set).
    ///   - calendar: Calendar whose time zone defines "local day".
    static func summary(latitude: Double, longitude: Double, now: Date = Date(),
                        calendar: Calendar = .current) -> DaySummary {
        let startDate = calendar.startOfDay(for: now)
        let endDate = calendar.date(byAdding: .day, value: 1, to: startDate) ?? startDate.addingTimeInterval(86400)
        let start = startDate.timeIntervalSince1970, end = endDate.timeIntervalSince1970
        let sun = riseSet({ sunAboveHorizon($0, lat: latitude, lon: longitude) }, start: start, end: end)
        let moon = riseSet({ moonAboveHorizon($0, lat: latitude, lon: longitude) }, start: start, end: end)
        var dayLength: TimeInterval?
        if let rise = sun.rise, let set = sun.set, set > rise {
            dayLength = set.timeIntervalSince(rise)
        } else if sun.upAllDay {
            dayLength = 86400
        } else if sun.downAllDay {
            dayLength = 0
        }
        return DaySummary(sun: sun, moon: moon, dayLengthSeconds: dayLength, phase: moonPhase(at: now),
                          nextFull: nextPhase(after: now, targetElongation: 180),
                          nextNew: nextPhase(after: now, targetElongation: 0))
    }
}
