import Foundation

/// Human-facing unit conversions — mirrors the conversion math in
/// apache/cgi-bin/_weather_readings.py exactly (same constants), so a
/// reading looks identical whether viewed on the web dashboard or here.
enum UnitConversion {
    static func celsiusToFahrenheit(_ celsius: Double) -> Double {
        round10(celsius * 9 / 5 + 32)
    }

    static func pascalsToMmHg(_ pascals: Double) -> Double {
        round10(pascals / 133.322)
    }

    static func mpsToKnots(_ metersPerSecond: Double) -> Double {
        round10(metersPerSecond * 1.943844)
    }

    private static func round10(_ value: Double) -> Double {
        (value * 10).rounded() / 10
    }
}

/// Per-measurement display string for the "latest reading" tiles — mirrors
/// MEASUREMENT_FORMATTERS in _weather_readings.py. Temperature shows both
/// units; pressure/wind show the converted unit only.
enum ReadingFormatter {
    static func displayString(measurementID: String, value: Double, unit: String) -> String {
        switch measurementID {
        case "4097": // Air Temperature
            let f = UnitConversion.celsiusToFahrenheit(value)
            return "\(formatValue(value)) °C / \(formatValue(f)) °F"
        case "4101": // Barometric Pressure
            return "\(formatValue(UnitConversion.pascalsToMmHg(value))) mmHg"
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
    static func chartValue(measurementID: String, rawValue: Double, fallbackUnit: String) -> (value: Double, unit: String) {
        switch measurementID {
        case "4097":
            return (UnitConversion.celsiusToFahrenheit(rawValue), "°F")
        case "4101":
            return (UnitConversion.pascalsToMmHg(rawValue), "mmHg")
        case "4105", "4191":
            return (UnitConversion.mpsToKnots(rawValue), "kn")
        default:
            return (rawValue, fallbackUnit)
        }
    }

    /// Trims to a sane number of decimals without dropping meaningful
    /// precision (mirrors Python's f"{value:g}" used throughout the web app).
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
