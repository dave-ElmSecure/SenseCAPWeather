import SwiftUI

/// The user's chosen display theme — persisted via `@AppStorage("appTheme")`
/// (same key used in both SenseCAP_WeatherApp.swift, where it's applied, and
/// DashboardView.swift, where it's picked; SwiftUI keeps both in sync since
/// they share one UserDefaults-backed key). `.system` means "don't override"
/// — follow the device's own appearance setting, light or dark, same as if
/// no theme had ever been chosen.
enum AppTheme: String, CaseIterable, Identifiable {
    /// Defer to the device/OS's own current appearance setting.
    case system
    /// Force the light appearance regardless of the device/OS setting.
    case light
    /// Force the dark appearance regardless of the device/OS setting.
    case dark

    /// Stable identity for `ForEach`/`Picker` use — just the raw string value.
    var id: String { rawValue }

    /// Human-readable name shown in the theme picker.
    var label: String {
        switch self {
        case .system: return String(localized: "System", comment: "Appearance option: follow the system light/dark setting")
        case .light: return String(localized: "Light", comment: "Appearance option: always light mode")
        case .dark: return String(localized: "Dark", comment: "Appearance option: always dark mode")
        }
    }

    /// SF Symbol name shown alongside `label` in the theme picker.
    var systemImage: String {
        switch self {
        case .system: return "circle.righthalf.filled"
        case .light: return "sun.max.fill"
        case .dark: return "moon.fill"
        }
    }

    /// nil tells SwiftUI to defer to the system setting rather than forcing one.
    var colorScheme: ColorScheme? {
        switch self {
        case .system: return nil
        case .light: return .light
        case .dark: return .dark
        }
    }
}
