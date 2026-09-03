import Foundation

/// Human-facing unit conversions — mirrors the conversion math in
/// apache/cgi-bin/_weather_readings.py exactly (same constants), so a
/// reading looks identical whether viewed on the web dashboard or here.
/// Each measurement's *selection* between these (Celsius vs Fahrenheit,
/// etc.) lives in UnitPreferences.swift; this enum is just the raw math.
enum UnitConversion {
    /// Converts a Celsius temperature to Fahrenheit, rounded to 1 decimal place.
    ///
    /// - Parameter celsius: Temperature in degrees Celsius.
    /// - Returns: The Fahrenheit value.
    static func celsiusToFahrenheit(_ celsius: Double) -> Double {
        round10(celsius * 9 / 5 + 32)
    }

    /// Converts a Fahrenheit temperature to Celsius — the inverse of
    /// `celsiusToFahrenheit`. Used by ForecastCards.swift to normalize
    /// NWS/Open-Meteo's forecast temperatures (always reported in °F —
    /// see Forecast.swift) into this file's canonical Celsius before
    /// running them through `TemperatureUnit.convert(celsius:)`, the same
    /// way SenseCAP's own (already-Celsius) readings do.
    ///
    /// - Parameter fahrenheit: Temperature in degrees Fahrenheit.
    /// - Returns: The Celsius value.
    static func fahrenheitToCelsius(_ fahrenheit: Double) -> Double {
        round10((fahrenheit - 32) * 5 / 9)
    }

    /// Converts a pressure reading from pascals to inches of mercury,
    /// rounded to 2 decimal places.
    ///
    /// - Parameter pascals: Pressure in pascals (Pa).
    /// - Returns: The inHg value.
    static func pascalsToInHg(_ pascals: Double) -> Double {
        round100(pascals * 0.0002953)
    }

    /// Converts a pressure reading from pascals to millimeters of mercury,
    /// rounded to 1 decimal place.
    ///
    /// - Parameter pascals: Pressure in pascals (Pa).
    /// - Returns: The mmHg value.
    static func pascalsToMmHg(_ pascals: Double) -> Double {
        round10(pascals / 133.322)
    }

    /// Converts a pressure reading from pascals to hectopascals, rounded to
    /// 1 decimal place.
    ///
    /// - Parameter pascals: Pressure in pascals (Pa).
    /// - Returns: The hPa value.
    static func pascalsToHPa(_ pascals: Double) -> Double {
        round10(pascals / 100)
    }

    /// Converts a speed reading from meters/second to knots, rounded to 1
    /// decimal place.
    ///
    /// - Parameter metersPerSecond: Speed in meters per second (m/s).
    /// - Returns: The knots value.
    static func mpsToKnots(_ metersPerSecond: Double) -> Double {
        round10(metersPerSecond * 1.943844)
    }

    /// Converts a speed reading from meters/second to miles/hour, rounded
    /// to 1 decimal place.
    ///
    /// - Parameter metersPerSecond: Speed in meters per second (m/s).
    /// - Returns: The mph value.
    static func mpsToMph(_ metersPerSecond: Double) -> Double {
        round10(metersPerSecond * 2.236936)
    }

    /// Converts a speed reading from meters/second to kilometers/hour,
    /// rounded to 1 decimal place.
    ///
    /// - Parameter metersPerSecond: Speed in meters per second (m/s).
    /// - Returns: The km/h value.
    static func mpsToKph(_ metersPerSecond: Double) -> Double {
        round10(metersPerSecond * 3.6)
    }

    /// One smoot, in meters — the height of Oliver R. Smoot, used since
    /// 1958 to mark off Cambridge, Massachusetts's Harvard Bridge in
    /// 5'7" increments (https://en.wikipedia.org/wiki/Smoot).
    private static let smootMeters = 1.7018

    /// One fortnight, in seconds (14 days).
    private static let fortnightSeconds: Double = 14 * 24 * 3600

    /// Converts a speed reading from meters/second to smoots/fortnight, a
    /// deliberately whimsical unit choice (see `smootMeters`) — rounded to
    /// the nearest whole smoot/fortnight, since at this unit's scale (a
    /// light breeze already runs well into the millions) a fractional
    /// smoot carries no meaningful precision.
    ///
    /// - Parameter metersPerSecond: Speed in meters per second (m/s).
    /// - Returns: The smoots/fortnight value.
    static func mpsToSmootsPerFortnight(_ metersPerSecond: Double) -> Double {
        (metersPerSecond * fortnightSeconds / smootMeters).rounded()
    }

    /// Converts a speed reading from miles/hour to meters/second — the
    /// inverse of `mpsToMph`. Used by ForecastCards.swift to normalize the
    /// numbers parsed out of NWS/Open-Meteo's wind-speed/gust text (always
    /// reported in mph — see Forecast.swift) into this file's canonical
    /// m/s before running them through `SpeedUnit.convert(metersPerSecond:)`,
    /// the same way SenseCAP's own (already-m/s) readings do.
    ///
    /// - Parameter milesPerHour: Speed in miles per hour.
    /// - Returns: The m/s value (unrounded — an intermediate step, not a
    ///   final display value; whatever `SpeedUnit.convert` computes from it
    ///   next does the actual display-rounding).
    static func mphToMps(_ milesPerHour: Double) -> Double {
        milesPerHour / 2.236936
    }

    /// Rounds `value` to 1 decimal place.
    ///
    /// - Parameter value: The value to round.
    /// - Returns: `value` rounded to the nearest tenth.
    private static func round10(_ value: Double) -> Double {
        (value * 10).rounded() / 10
    }

    /// Rounds `value` to 2 decimal places — used for inHg, where 1 decimal
    /// (as `round10` gives every other conversion here) is too coarse to
    /// show meaningful pressure movement.
    ///
    /// - Parameter value: The value to round.
    /// - Returns: `value` rounded to the nearest hundredth.
    private static func round100(_ value: Double) -> Double {
        (value * 100).rounded() / 100
    }
}

/// Per-measurement display string for the "latest reading" tiles — mirrors
/// MEASUREMENT_FORMATTERS in _weather_readings.py, parameterized by the
/// caller's current UnitPreferences (Settings menu) rather than a single
/// hardcoded unit per measurement.
enum ReadingFormatter {
    /// Builds the display string for one reading's tile.
    ///
    /// - Parameters:
    ///   - measurementID: SenseCAP measurement_id string identifying the
    ///     reading type; determines which conversion (if any) is applied.
    ///   - value: The raw measurement value, in SenseCAP's own unit.
    ///   - unit: SenseCAP's own unit string, used for measurements with no
    ///     registered conversion.
    ///   - preferences: The user's currently-selected display units.
    /// - Returns: e.g. "69.8 °F" for temperature, "29.92 inHg" for
    ///   pressure, "5.2 kn" for wind speed/gust (all per `preferences`), or
    ///   "<value> <unit>" for anything else.
    static func displayString(measurementID: String, value: Double, unit: String, preferences: UnitPreferences) -> String {
        switch measurementID {
        case "4097": // Air Temperature
            let converted = preferences.temperature.convert(celsius: value)
            return "\(formatValue(converted)) \(preferences.temperature.symbol)"
        case "4101": // Barometric Pressure
            let converted = preferences.pressure.convert(pascals: value)
            return "\(formatValue(converted)) \(preferences.pressure.symbol)"
        case "4105", "4191": // Wind Speed / Peak Wind Gust
            let converted = preferences.speed.convert(metersPerSecond: value)
            return "\(formatValue(converted)) \(preferences.speed.symbol)"
        case "4113", "4213": // Rainfall (hourly) / Rain (Last 24h)
            // Always exactly one decimal place, rather than
            // `formatValue`'s significant-digits behavior: a rain figure
            // is a sum of tipping-bucket increments (0.254 mm apiece), so
            // %g renders it as a long tail of digits ("3.048", "0.762")
            // that reads as precision the measurement doesn't have. One
            // decimal also keeps the two rain tiles reading consistently
            // as the figure grows through the day, instead of shedding
            // decimals as it crosses each order of magnitude.
            let suffix = unit.isEmpty ? "" : " \(unit)"
            return "\(String(format: "%.1f", value))\(suffix)"
        default:
            let suffix = unit.isEmpty ? "" : " \(unit)"
            return "\(formatValue(value))\(suffix)"
        }
    }

    /// A single numeric value + its display unit, for the history chart.
    /// Mirrors MEASUREMENT_VALUE_CONVERTERS in _weather_readings.py, also
    /// parameterized by `preferences`.
    ///
    /// - Parameters:
    ///   - measurementID: SenseCAP measurement_id string identifying the
    ///     reading type; determines which conversion (if any) is applied.
    ///   - rawValue: The raw measurement value, in SenseCAP's own unit.
    ///   - fallbackUnit: Unit string to report when `measurementID` has no
    ///     registered converter (`rawValue` is then used as-is).
    ///   - preferences: The user's currently-selected display units.
    /// - Returns: A `(value, unit)` tuple: the converted value and its
    ///   display unit, or `(rawValue, fallbackUnit)` when unconverted.
    static func chartValue(measurementID: String, rawValue: Double, fallbackUnit: String, preferences: UnitPreferences) -> (value: Double, unit: String) {
        switch measurementID {
        case "4097":
            return (preferences.temperature.convert(celsius: rawValue), preferences.temperature.symbol)
        case "4101":
            return (preferences.pressure.convert(pascals: rawValue), preferences.pressure.symbol)
        case "4105", "4191":
            return (preferences.speed.convert(metersPerSecond: rawValue), preferences.speed.symbol)
        default:
            return (rawValue, fallbackUnit)
        }
    }

    /// Trims to a sane number of decimals without dropping meaningful
    /// precision, matching Python's `f"{value:g}"` used throughout the web
    /// app exactly, so one reading renders identically in both places.
    ///
    /// `%g` is the same formatter Python's `:g` is specified in terms of, so
    /// deferring to it is the match rather than an approximation of one. An
    /// earlier version of this hand-rolled "whole number, else 2 decimal
    /// places" instead, which quietly disagreed with the web dashboard in
    /// both directions: it truncated a 0.254 mm rainfall reading to "0.25",
    /// and rendered 12345.678 as "12345.68" where the web showed "12345.7".
    ///
    /// - Parameter value: The numeric value to format.
    /// - Returns: `value` rendered to 6 significant digits, with
    ///   insignificant trailing zeros (and a trailing decimal point) removed
    ///   — switching to exponential notation at the same thresholds `%g`
    ///   itself uses (exponent < -4, or >= 6).
    static func formatValue(_ value: Double) -> String {
        String(format: "%g", value)
    }
}
