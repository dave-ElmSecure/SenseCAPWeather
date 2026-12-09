import Foundation

/// Adopted by TemperatureUnit/PressureUnit/SpeedUnit so `allCasesSortedByLabel`
/// below can be shared rather than reimplemented per enum. `CaseIterable`'s
/// own `allCases` lists cases in declaration order (raw-passthrough case
/// first, by convention in this file) — UnitsSettingsView wants each
/// category's Picker rows sorted alphabetically instead, independent of
/// that declaration order.
protocol LabeledUnit {
    /// Label shown in the unit picker.
    var label: String { get }
}

extension CaseIterable where Self: LabeledUnit {
    /// `allCases`, sorted alphabetically by `label` — what UnitsSettingsView's
    /// Pickers actually iterate, so adding a new case never has to worry
    /// about where in the (otherwise meaningful) declaration order it goes.
    /// Case-insensitive (`localizedCaseInsensitiveCompare`, not a plain `<`):
    /// every label here happens to start with a capital letter today, but a
    /// plain `<` sorts by raw Unicode scalar value, where every uppercase
    /// letter sorts before every lowercase one — a future label that
    /// doesn't start capitalized (or one with a lowercase word earlier in
    /// its sort-deciding position) would otherwise land in the wrong spot.
    static var allCasesSortedByLabel: [Self] {
        allCases.sorted { $0.label.localizedCaseInsensitiveCompare($1.label) == .orderedAscending }
    }
}

/// User-selectable display unit for Temperature (measurement_id
/// "4097"). SenseCAP's own raw unit is Celsius, so `.celsius` is a
/// pass-through and `.fahrenheit` is the only real conversion.
enum TemperatureUnit: String, CaseIterable, Identifiable, Codable, LabeledUnit {
    case celsius, fahrenheit

    var id: String { rawValue }

    /// Label shown in the unit picker, in the user's language.
    var label: String {
        switch self {
        case .celsius: return String(localized: "Celsius (°C)", comment: "Unit picker option")
        case .fahrenheit: return String(localized: "Fahrenheit (°F)", comment: "Unit picker option")
        }
    }

    /// Short unit suffix shown alongside a formatted value.
    var symbol: String {
        switch self {
        case .celsius: return "°C"
        case .fahrenheit: return "°F"
        }
    }

    /// Converts a raw Celsius value (SenseCAP's own unit) to this unit.
    ///
    /// - Parameter celsius: Temperature in degrees Celsius.
    /// - Returns: The value in this unit.
    func convert(celsius: Double) -> Double {
        switch self {
        case .celsius: return celsius
        case .fahrenheit: return UnitConversion.celsiusToFahrenheit(celsius)
        }
    }
}

/// User-selectable display unit for Barometric Pressure (measurement_id
/// "4101"). SenseCAP's own raw unit is pascals; every case here is a
/// conversion away from it (Pa itself isn't offered as a display option).
enum PressureUnit: String, CaseIterable, Identifiable, Codable, LabeledUnit {
    case inHg, mmHg, hPa

    var id: String { rawValue }

    /// Label shown in the unit picker.
    var label: String {
        switch self {
        case .inHg: return String(localized: "Inches of Mercury (inHg)", comment: "Unit picker option")
        case .mmHg: return String(localized: "Millimeters of Mercury (mmHg)", comment: "Unit picker option")
        case .hPa: return String(localized: "Hectopascals (hPa)", comment: "Unit picker option")
        }
    }

    /// Short unit suffix shown alongside a formatted value.
    var symbol: String {
        switch self {
        case .inHg: return "inHg"
        case .mmHg: return "mmHg"
        case .hPa: return "hPa"
        }
    }

    /// Converts a raw pascal value (SenseCAP's own unit) to this unit.
    ///
    /// - Parameter pascals: Pressure in pascals.
    /// - Returns: The value in this unit.
    func convert(pascals: Double) -> Double {
        switch self {
        case .inHg: return UnitConversion.pascalsToInHg(pascals)
        case .mmHg: return UnitConversion.pascalsToMmHg(pascals)
        case .hPa: return UnitConversion.pascalsToHPa(pascals)
        }
    }
}

/// User-selectable display unit for Wind Speed / Peak Wind Gust
/// (measurement_ids "4105"/"4191"). SenseCAP's own raw unit is
/// meters/second, so `.metersPerSecond` is a pass-through.
enum SpeedUnit: String, CaseIterable, Identifiable, Codable, LabeledUnit {
    case metersPerSecond, knots, mph, kph
    /// Smoots per fortnight — a whimsical option (the smoot is Oliver R.
    /// Smoot's height, used since 1958 to mark off Cambridge, Massachusetts's
    /// Harvard Bridge: https://en.wikipedia.org/wiki/Smoot; a fortnight is
    /// 14 days), included alongside the serious units above by request.
    case smootsPerFortnight

    var id: String { rawValue }

    /// Label shown in the unit picker.
    var label: String {
        switch self {
        case .metersPerSecond: return String(localized: "Meters/Second (m/s)", comment: "Unit picker option")
        case .knots: return String(localized: "Knots (kn)", comment: "Unit picker option")
        case .mph: return String(localized: "Miles/Hour (mph)", comment: "Unit picker option")
        case .kph: return String(localized: "Kilometers/Hour (km/h)", comment: "Unit picker option")
        case .smootsPerFortnight: return String(localized: "Smoots/Fortnight (s/f)", comment: "Unit picker option")
        }
    }

    /// Short unit suffix shown alongside a formatted value.
    var symbol: String {
        switch self {
        case .metersPerSecond: return "m/s"
        case .knots: return "kn"
        case .mph: return "mph"
        case .kph: return "km/h"
        case .smootsPerFortnight: return "s/f"
        }
    }

    /// Converts a raw meters/second value (SenseCAP's own unit) to this unit.
    ///
    /// - Parameter metersPerSecond: Speed in meters per second.
    /// - Returns: The value in this unit.
    func convert(metersPerSecond: Double) -> Double {
        switch self {
        case .metersPerSecond: return metersPerSecond
        case .knots: return UnitConversion.mpsToKnots(metersPerSecond)
        case .mph: return UnitConversion.mpsToMph(metersPerSecond)
        case .kph: return UnitConversion.mpsToKph(metersPerSecond)
        case .smootsPerFortnight: return UnitConversion.mpsToSmootsPerFortnight(metersPerSecond)
        }
    }
}

/// The `@AppStorage` keys the three unit pickers (DashboardView's overflow
/// menu) are persisted under, plus the defaults every `@AppStorage`
/// declaration below uses — chosen to match this app's single-unit
/// conversions from before per-user unit selection existed (Fahrenheit,
/// inHg, knots), so a fresh install looks the same as before. Declared once
/// here and reused by every `@AppStorage(UnitPreferenceKeys.temperature)`
/// etc. declaration (DashboardView, TileView, HistoryChartView,
/// SenseCAP_WeatherApp) — SwiftUI's `@AppStorage` reads/writes the same
/// underlying UserDefaults value across every property declared with the
/// same key, the same pattern this app already uses for "appTheme".
enum UnitPreferenceKeys {
    static let temperature = "unitTemperature"
    static let pressure = "unitPressure"
    static let speed = "unitSpeed"

    static let defaultTemperature = TemperatureUnit.fahrenheit
    static let defaultPressure = PressureUnit.inHg
    static let defaultSpeed = SpeedUnit.knots
}

/// The three unit choices bundled together — a convenience for call sites
/// (ReadingFormatter, WatchConnectivityManager) that need all three at
/// once rather than one `@AppStorage` value apiece.
struct UnitPreferences: Equatable {
    var temperature: TemperatureUnit
    var pressure: PressureUnit
    var speed: SpeedUnit

    /// The same defaults `UnitPreferenceKeys` documents — used by previews
    /// and tests that don't need a live `@AppStorage`-backed value.
    static let `default` = UnitPreferences(
        temperature: UnitPreferenceKeys.defaultTemperature,
        pressure: UnitPreferenceKeys.defaultPressure,
        speed: UnitPreferenceKeys.defaultSpeed
    )
}
