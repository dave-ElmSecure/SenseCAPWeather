import Foundation

/// Everything the Home Screen / Lock Screen widgets (and the watch's
/// complications) need to fetch and format a reading on their own: the
/// SenseCAP credentials, the user's display units, and the station's
/// position (for sunrise/sunset).
///
/// Widgets run in their own (sandboxed) process and can't read the app's
/// UserDefaults or its keychain items, so the app writes this as one JSON
/// item both can reach — see `WidgetConfigStore` for where, on macOS.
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
///
/// macOS differs from iOS here. Keychain sharing (access groups, or the
/// data-protection keychain at all) needs a provisioning-profile-backed
/// entitlement on macOS — SecItemAdd fails with errSecMissingEntitlement
/// (-34018) under this project's automatic signing — whereas a
/// Team-ID-prefixed App Group needs no profile. So the config is a small
/// JSON file in that App Group's container, written with owner-only (0600)
/// permissions. That's weaker than the keychain: any process running as the
/// same user can read the file, API key included. The app's own copy of the
/// credentials stays in the keychain.
enum WidgetConfigStore {
    /// The App Group shared with the widget extension (see
    /// SenseCAP_Weather.entitlements).
    static let appGroup = "439DFSB44F.org.davemercer.sensecap-weather"

    /// The file inside the group container.
    static let fileName = "widget-config.json"

    /// The file's URL, or nil if the group container isn't available.
    static var fileURL: URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroup)?
            .appendingPathComponent(fileName)
    }

    /// The stored JSON, or nil.
    private static func read() -> String? {
        guard let url = fileURL, let data = try? Data(contentsOf: url) else { return nil }
        return String(data: data, encoding: .utf8)
    }

    /// Writes the JSON atomically, then restricts it to the owner.
    ///
    /// - Returns: True on success.
    @discardableResult
    static func write(_ json: String) -> Bool {
        guard let url = fileURL else { return false }
        do {
            try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
            try Data(json.utf8).write(to: url, options: .atomic)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
            return true
        } catch {
            return false
        }
    }

    /// The config the app last saved, or nil if there's none (not onboarded,
    /// or reset).
    static func load() -> WidgetConfig? {
        guard let json = read() else { return nil }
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
        write(json)
        return true
    }

    /// Removes the config (on Settings → Reset), so widgets show their
    /// "open the app" placeholder.
    static func clear() {
        if let url = fileURL { try? FileManager.default.removeItem(at: url) }
    }
}
