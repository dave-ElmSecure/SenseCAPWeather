import Foundation

/// Derived weather values for the Derived card: NWS heat index and wind
/// chill (each shown separately whenever it's defined, unlike `FeelsLike`'s
/// single figure), heating/cooling degree days, and Hargreaves reference
/// evapotranspiration. All metric (°C, mm). A line-for-line port of
/// apache/cgi-bin/_derived.py.
enum DerivedValues {
    /// Air temperature at or above which the heat index is defined, °F.
    static let heatIndexMinF = 80.0

    /// Air temperature at or below which the wind chill is defined, °F.
    static let windChillMaxF = 50.0

    /// Wind speed at or above which the wind chill is defined, mph.
    static let windChillMinMph = 3.0

    /// Degree-day base temperature: 65 °F (18.333 °C), the US convention.
    static let degreeDayBaseC = (65.0 - 32.0) * 5.0 / 9.0

    /// Solar constant, MJ m⁻² min⁻¹ (FAO-56 eq. 21).
    static let solarConstant = 0.0820

    /// MJ m⁻² day⁻¹ to mm/day of evaporation (FAO-56 eq. 20).
    static let mjToMM = 0.408

    /// The NWS heat index in °C (0.1), or nil below 80 °F or without humidity.
    ///
    /// - Parameters:
    ///   - airC: Air temperature, °C.
    ///   - humidity: Relative humidity, 0–100 %.
    static func heatIndexC(airC: Double?, humidity: Double?) -> Double? {
        guard let airC, let humidity else { return nil }
        let t = airC * 9 / 5 + 32
        guard t >= heatIndexMinF else { return nil }
        let rh = humidity
        let simple = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094)
        var hi = simple
        if (simple + t) / 2 >= 80 {
            hi = -42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
                - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
                + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh
            if rh < 13, t <= 112 {
                hi -= ((13 - rh) / 4) * ((17 - abs(t - 95)) / 17).squareRoot()
            } else if rh > 85, t <= 87 {
                hi += ((rh - 85) / 10) * ((87 - t) / 5)
            }
        }
        return (((hi - 32) * 5 / 9) * 10).rounded() / 10
    }

    /// The NWS (2001) wind chill in °C (0.1), or nil above 50 °F, under 3 mph,
    /// or without wind.
    ///
    /// - Parameters:
    ///   - airC: Air temperature, °C.
    ///   - windMetersPerSecond: Wind speed, m/s.
    static func windChillC(airC: Double?, windMetersPerSecond: Double?) -> Double? {
        guard let airC, let wind = windMetersPerSecond else { return nil }
        let t = airC * 9 / 5 + 32
        let mph = wind * 2.236936
        guard t <= windChillMaxF, mph >= windChillMinMph else { return nil }
        let v = pow(mph, 0.16)
        let f = 35.74 + 0.6215 * t - 35.75 * v + 0.4275 * t * v
        return (((f - 32) * 5 / 9) * 10).rounded() / 10
    }

    /// Heating and cooling degree days for one day (mean-temperature method).
    ///
    /// - Returns: (heating, cooling) in °C·days, both ≥ 0, at most one non-zero.
    static func degreeDays(minC: Double, maxC: Double) -> (heating: Double, cooling: Double) {
        let mean = (minC + maxC) / 2
        return (Swift.max(0, degreeDayBaseC - mean), Swift.max(0, mean - degreeDayBaseC))
    }

    /// Daily extraterrestrial radiation Ra (FAO-56 eqs. 21–25), MJ m⁻² day⁻¹, ≥ 0.
    ///
    /// - Parameters:
    ///   - latitude: Degrees north.
    ///   - dayOfYear: 1–366.
    static func extraterrestrialRadiation(latitude: Double, dayOfYear: Int) -> Double {
        let phi = latitude * .pi / 180
        let j = Double(dayOfYear)
        let dr = 1 + 0.033 * cos(2 * .pi * j / 365)
        let delta = 0.409 * sin(2 * .pi * j / 365 - 1.39)
        let ws = acos(Swift.max(-1, Swift.min(1, -tan(phi) * tan(delta))))
        let ra = (24 * 60 / .pi) * solarConstant * dr * (ws * sin(phi) * sin(delta) + cos(phi) * cos(delta) * sin(ws))
        return Swift.max(0, ra)
    }

    /// Hargreaves–Samani reference evapotranspiration (FAO-56 eq. 52), mm/day
    /// (0.1), ≥ 0. Needs only the temperature range and latitude.
    static func hargreavesET0(minC: Double, maxC: Double, latitude: Double, dayOfYear: Int) -> Double {
        let ra = mjToMM * extraterrestrialRadiation(latitude: latitude, dayOfYear: dayOfYear)
        let spread = Swift.max(0, maxC - minC)
        let mean = (minC + maxC) / 2
        return (Swift.max(0, 0.0023 * (mean + 17.8) * spread.squareRoot() * ra) * 10).rounded() / 10
    }
}
