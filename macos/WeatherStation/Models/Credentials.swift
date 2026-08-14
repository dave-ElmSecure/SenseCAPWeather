import Foundation

/// The three values collected once during onboarding (mirrors apache/config.ini's
/// [sensecap] section: device_eui, api_id, api_key).
struct Credentials: Equatable {
    var deviceEUI: String
    var apiID: String
    var apiKey: String
}

/// Persists credentials so onboarding only ever runs once. The device EUI
/// isn't a secret, so it lives in UserDefaults; the API ID/key go in the
/// Keychain, matching how a real credential belongs on an Apple platform.
@Observable
final class CredentialsStore {
    private enum Key {
        static let deviceEUI = "deviceEUI"
        static let apiID = "apiID"
        static let apiKey = "apiKey"
    }

    private(set) var credentials: Credentials?

    init() {
        credentials = Self.load()
    }

    var hasCredentials: Bool { credentials != nil }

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
        credentials = nil
    }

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
