import Foundation

/// The three values collected once during onboarding (mirrors apache/config.ini's
/// [sensecap] section: device_eui, api_id, api_key).
struct Credentials: Equatable {
    /// The SenseCAP device EUI identifying which station this app talks to.
    var deviceEUI: String
    /// SenseCAP application/API ID, used for HTTP Basic auth.
    var apiID: String
    /// SenseCAP API key, used for HTTP Basic auth.
    var apiKey: String
}

/// Persists credentials so onboarding only ever runs once. The device EUI
/// isn't a secret, so it lives in UserDefaults; the API ID/key go in the
/// Keychain, matching how a real credential belongs on an Apple platform.
@Observable
final class CredentialsStore {
    /// UserDefaults/Keychain key names, namespaced here so they can't be
    /// mistyped inline at each call site below.
    private enum Key {
        /// UserDefaults key the device EUI is stored under (not a secret).
        static let deviceEUI = "deviceEUI"
        /// Keychain key the SenseCAP API ID is stored under.
        static let apiID = "apiID"
        /// Keychain key the SenseCAP API key is stored under.
        static let apiKey = "apiKey"
    }

    /// The currently-saved credentials, or nil if onboarding hasn't
    /// completed yet (or `clear()` was called). Read-only from outside this
    /// class; only `save(_:)`/`clear()` may change it.
    private(set) var credentials: Credentials?

    /// Creates the store, loading any previously-saved credentials from
    /// UserDefaults/Keychain immediately.
    init() {
        // ScreenshotMode's credentials (Debug builds only, and only when the
        // screenshot script sets them) are used in memory, never saved.
        credentials = ScreenshotMode.credentials ?? Self.load()
    }

    /// Whether onboarding has already completed and credentials are on file.
    var hasCredentials: Bool { credentials != nil }

    /// Persists `credentials` (device EUI to UserDefaults, API ID/key to the
    /// Keychain) and updates the in-memory `credentials` property to match.
    ///
    /// - Parameter credentials: The values to save.
    func save(_ credentials: Credentials) {
        UserDefaults.standard.set(credentials.deviceEUI, forKey: Key.deviceEUI)
        KeychainStore.set(credentials.apiID, forKey: Key.apiID)
        KeychainStore.set(credentials.apiKey, forKey: Key.apiKey)
        self.credentials = credentials
    }

    /// Clears saved credentials so onboarding runs again (e.g. "Reset" in Settings).
    func clear() {
        UserDefaults.standard.removeObject(forKey: Key.deviceEUI)
        KeychainStore.delete(forKey: Key.apiID)
        KeychainStore.delete(forKey: Key.apiKey)
        // The widgets' copy too, so they fall back to their setup placeholder.
        WidgetConfigStore.clear()
        credentials = nil
    }

    /// Loads a `Credentials` value from UserDefaults/Keychain, if a complete
    /// set is present.
    ///
    /// - Returns: The saved credentials, or nil if any of the three pieces
    ///   is missing or empty (treated as "never onboarded").
    private static func load() -> Credentials? {
        guard
            let deviceEUI = UserDefaults.standard.string(forKey: Key.deviceEUI), !deviceEUI.isEmpty,
            let apiID = KeychainStore.get(forKey: Key.apiID), !apiID.isEmpty,
            let apiKey = KeychainStore.get(forKey: Key.apiKey), !apiKey.isEmpty
        else {
            return nil
        }
        return Credentials(deviceEUI: deviceEUI, apiID: apiID, apiKey: apiKey)
    }
}
