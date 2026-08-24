import Foundation

/// Human-facing unit conversions — mirrors the conversion math in
/// apache/cgi-bin/_weather_readings.py exactly (same constants), so a
/// reading looks identical whether viewed on the web dashboard or here.
enum UnitConversion {
    /// Converts a Celsius temperature to Fahrenheit, rounded to 1 decimal place.
    ///
    /// - Parameter celsius: Temperature in degrees Celsius.
    /// - Returns: The Fahrenheit value.
    static func celsiusToFahrenheit(_ celsius: Double) -> Double {
        round10(celsius * 9 / 5 + 32)
    }

    /// Converts a pressure reading from pascals to inches of mercury,
    /// rounded to 2 decimal places.
    ///
    /// - Parameter pascals: Pressure in pascals (Pa).
    /// - Returns: The inHg value.
    static func pascalsToInHg(_ pascals: Double) -> Double {
        round100(pascals * 0.0002953)
    }

    /// Converts a speed reading from meters/second to knots, rounded to 1
    /// decimal place.
    ///
    /// - Parameter metersPerSecond: Speed in meters per second (m/s).
    /// - Returns: The knots value.
    static func mpsToKnots(_ metersPerSecond: Double) -> Double {
        round10(metersPerSecond * 1.943844)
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
/// MEASUREMENT_FORMATTERS in _weather_readings.py. Temperature shows both
/// units; pressure/wind show the converted unit only.
enum ReadingFormatter {
    /// Builds the combined display string for one reading's tile.
    ///
    /// - Parameters:
    ///   - measurementID: SenseCAP measurement_id string identifying the
    ///     reading type; determines which conversion (if any) is applied.
    ///   - value: The raw measurement value, in SenseCAP's own unit.
    ///   - unit: SenseCAP's own unit string, used for measurements with no
    ///     registered conversion.
    /// - Returns: e.g. "21.0 °C / 69.8 °F" for temperature, "29.92 inHg"
    ///   for pressure, "5.2 kn" for wind speed/gust, or "<value> <unit>"
    ///   for anything else.
    static func displayString(measurementID: String, value: Double, unit: String) -> String {
        switch measurementID {
        case "4097": // Air Temperature
            let f = UnitConversion.celsiusToFahrenheit(value)
            return "\(formatValue(value)) °C / \(formatValue(f)) °F"
        case "4101": // Barometric Pressure
            return "\(formatValue(UnitConversion.pascalsToInHg(value))) inHg"
        case "4105", "4191": // Wind Speed / Peak Wind Gust
            return "\(formatValue(UnitConversion.mpsToKnots(value))) kn"
        default:
            let suffix = unit.isEmpty ? "" : " \(unit)"
            return "\(formatValue(value))\(suffix)"
        }
    }

    /// A single numeric value + its display unit, for the history chart
    /// (unlike displayString above, which combines C/F into one string —
    /// a chart needs one y-axis, so it picks the converted unit only).
    /// Mirrors MEASUREMENT_VALUE_CONVERTERS in _weather_readings.py.
    ///
    /// - Parameters:
    ///   - measurementID: SenseCAP measurement_id string identifying the
    ///     reading type; determines which conversion (if any) is applied.
    ///   - rawValue: The raw measurement value, in SenseCAP's own unit.
    ///   - fallbackUnit: Unit string to report when `measurementID` has no
    ///     registered converter (`rawValue` is then used as-is).
    /// - Returns: A `(value, unit)` tuple: the converted value and its
    ///   display unit, or `(rawValue, fallbackUnit)` when unconverted.
    static func chartValue(measurementID: String, rawValue: Double, fallbackUnit: String) -> (value: Double, unit: String) {
        switch measurementID {
        case "4097":
            return (UnitConversion.celsiusToFahrenheit(rawValue), "°F")
        case "4101":
            return (UnitConversion.pascalsToInHg(rawValue), "inHg")
        case "4105", "4191":
            return (UnitConversion.mpsToKnots(rawValue), "kn")
        default:
            return (rawValue, fallbackUnit)
        }
    }

    /// Trims to a sane number of decimals without dropping meaningful
    /// precision (mirrors Python's f"{value:g}" used throughout the web app).
    ///
    /// - Parameter value: The numeric value to format.
    /// - Returns: `value` as a plain integer string if it's a whole number
    ///   (and small enough to represent exactly), otherwise formatted to 2
    ///   decimal places with trailing zeros (and a trailing decimal point)
    ///   trimmed.
    static func formatValue(_ value: Double) -> String {
        if value == value.rounded() && abs(value) < 1e15 {
            return String(Int(value))
        }
        var text = String(format: "%.2f", value)
        while text.hasSuffix("0") { text.removeLast() }
        if text.hasSuffix(".") { text.removeLast() }
        return text
    }
}
