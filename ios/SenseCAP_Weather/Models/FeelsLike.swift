import Foundation

/// "Feels like" temperature for the Air Temperature tile — the US National
/// Weather Service's wind chill (cold and windy) and heat index (hot and
/// humid) formulas, from the station's own temperature, humidity, and wind
/// speed. Shown only when one of them applies and differs from the actual
/// temperature by at least `minimumDifferenceF`. Mirrors
/// apache/cgi-bin/_weather_readings.py's `feels_like_c()`.
enum FeelsLike {
    /// Smallest gap from the actual temperature worth showing, in °F — 1 °F;
    /// below that the line would just repeat the tile's own value.
    static let minimumDifferenceF = 1.0

    /// Computes the feels-like temperature.
    ///
    /// Wind chill (NWS 2001 formula) applies at or below 50 °F with wind of
    /// at least 3 mph. Heat index applies at or above 80 °F: NWS's simple
    /// formula, switching to the Rothfusz regression (with NWS's low- and
    /// high-humidity adjustments) once the simple result reaches 80 °F, as
    /// the NWS's own calculator does.
    ///
    /// - Parameters:
    ///   - airC: Air temperature, °C (SenseCAP "4097").
    ///   - humidity: Relative humidity, 0–100 % ("4098"), or nil if the
    ///     station doesn't report it (no heat index then).
    ///   - windMetersPerSecond: Wind speed, m/s ("4105"), or nil if not
    ///     reported (no wind chill then).
    /// - Returns: The feels-like temperature in °C, rounded to 0.1, or nil
    ///   when neither formula applies or the result is within
    ///   `minimumDifferenceF` of the actual temperature.
    static func temperatureC(airC: Double, humidity: Double?, windMetersPerSecond: Double?) -> Double? {
        let tempF = airC * 9 / 5 + 32
        var feelsF: Double?

        if tempF <= 50, let wind = windMetersPerSecond {
            let windMph = wind * 2.236936
            if windMph >= 3 {
                let v = pow(windMph, 0.16)
                feelsF = 35.74 + 0.6215 * tempF - 35.75 * v + 0.4275 * tempF * v
            }
        } else if tempF >= 80, let rh = humidity {
            feelsF = heatIndexF(tempF: tempF, humidity: rh)
        }

        guard let feels = feelsF, abs(feels - tempF) >= minimumDifferenceF else { return nil }
        return (((feels - 32) * 5 / 9) * 10).rounded() / 10
    }

    /// The NWS heat index, in °F.
    ///
    /// - Parameters:
    ///   - tempF: Air temperature, °F.
    ///   - humidity: Relative humidity, 0–100 %.
    /// - Returns: The heat index, °F.
    private static func heatIndexF(tempF t: Double, humidity rh: Double) -> Double {
        let simple = 0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094)
        guard (simple + t) / 2 >= 80 else { return simple }
        var hi = -42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
            - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
            + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh
        if rh < 13, t >= 80, t <= 112 {
            hi -= ((13 - rh) / 4) * ((17 - abs(t - 95)) / 17).squareRoot()
        } else if rh > 85, t >= 80, t <= 87 {
            hi += ((rh - 85) / 10) * ((87 - t) / 5)
        }
        return hi
    }
}
