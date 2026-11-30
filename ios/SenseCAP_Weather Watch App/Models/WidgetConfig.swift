import Foundation

/// Everything the Home Screen / Lock Screen widgets (and the watch's
/// complications) need to fetch and format a reading on their own: the
/// SenseCAP credentials, the user's display units, and the station's
/// position (for sunrise/sunset).
///
/// Widgets run in their own process and can't read the app's UserDefaults
/// or its keychain items. With this project's wildcard ad-hoc profile App
/// Groups aren't available, but keychain sharing is (the profile grants
/// `439DFSB44F.*`). So the app writes this as one JSON item to the keychain
/// access group both targets list first in `keychain-access-groups` (see
/// SenseCAP_Weather.entitlements). New keychain items land in that first
/// group by default, which is why `KeychainStore` needs no access-group
/// parameter.
struct WidgetConfig: Codable, Equatable {
    /// SenseCAP device EUI.
    var deviceEUI: String
    /// SenseCAP API ID.
    var apiID: String
    /// SenseCAP API key.
    var apiKey: String
    /// Temperature unit raw value (see `TemperatureUnit`).
    var temperatureUnit: String
    /// Pressure unit raw value (see `PressureUnit`).
    var pressureUnit: String
    /// Speed unit raw value (see `SpeedUnit`).
    var speedUnit: String
    /// Station latitude, or nil if SenseCAP has none on file.
    var latitude: Double?
    /// Station longitude, or nil.
    var longitude: Double?

    /// The credentials, for a `SenseCAPClient`.
    var credentials: Credentials {
        Credentials(deviceEUI: deviceEUI, apiID: apiID, apiKey: apiKey)
    }

    /// The display units, falling back to the app's defaults for unknown values.
    var unitPreferences: UnitPreferences {
        UnitPreferences(
            temperature: TemperatureUnit(rawValue: temperatureUnit) ?? UnitPreferenceKeys.defaultTemperature,
            pressure: PressureUnit(rawValue: pressureUnit) ?? UnitPreferenceKeys.defaultPressure,
            speed: SpeedUnit(rawValue: speedUnit) ?? UnitPreferenceKeys.defaultSpeed)
    }
}

/// Reads and writes the shared `WidgetConfig`.
enum WidgetConfigStore {
    /// Keychain account the JSON is stored under.
    static let key = "widgetConfig"

    /// The config the app last saved, or nil if there's none (not onboarded,
    /// or reset).
    static func load() -> WidgetConfig? {
        guard let json = KeychainStore.get(forKey: key) else { return nil }
        return try? JSONDecoder().decode(WidgetConfig.self, from: Data(json.utf8))
    }

    /// Saves the config built from the current credentials, the unit
    /// settings in `defaults`, and `position` (kept from the previous save
    /// when nil, so a failed position lookup doesn't erase it).
    ///
    /// - Parameters:
    ///   - credentials: The saved credentials.
    ///   - position: The station position, if known.
    ///   - defaults: Where the unit pickers store their choices.
    /// - Returns: True if the stored config changed (so widgets should reload).
    @discardableResult
    static func save(credentials: Credentials, position: DevicePosition?,
                     defaults: UserDefaults = .standard) -> Bool {
        let previous = load()
        let config = WidgetConfig(
            deviceEUI: credentials.deviceEUI, apiID: credentials.apiID, apiKey: credentials.apiKey,
            temperatureUnit: defaults.string(forKey: UnitPreferenceKeys.temperature) ?? UnitPreferenceKeys.defaultTemperature.rawValue,
            pressureUnit: defaults.string(forKey: UnitPreferenceKeys.pressure) ?? UnitPreferenceKeys.defaultPressure.rawValue,
            speedUnit: defaults.string(forKey: UnitPreferenceKeys.speed) ?? UnitPreferenceKeys.defaultSpeed.rawValue,
            latitude: position?.latitude ?? previous?.latitude,
            longitude: position?.longitude ?? previous?.longitude)
        guard config != previous, let data = try? JSONEncoder().encode(config),
              let json = String(data: data, encoding: .utf8) else { return false }
        KeychainStore.set(json, forKey: key)
        return true
    }

    /// Removes the config (on Settings → Reset), so widgets show their
    /// "open the app" placeholder.
    static func clear() {
        KeychainStore.delete(forKey: key)
    }
}
