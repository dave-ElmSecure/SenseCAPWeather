import Foundation

/// The three values needed to talk to SenseCAP (mirrors apache/config.ini's
/// [sensecap] section: device_eui, api_id, api_key, and ios/'s identical
/// struct). Unlike iOS/macOS, this app has no onboarding UI of its own —
/// these arrive from the paired iPhone app over WatchConnectivity (see
/// Connectivity/WatchConnectivityManager.swift) and are persisted here so
/// the watch keeps working (on cached readings' worth of setup, at least)
/// even when the phone isn't nearby.
struct Credentials: Equatable, Sendable {
    var deviceEUI: String
    var apiID: String
    var apiKey: String
}

/// Persists credentials so they survive relaunch without needing a fresh
/// WatchConnectivity message every time. The device EUI isn't a secret, so
/// it lives in UserDefaults; the API ID/key go in the Keychain — same split
/// as CredentialsStore on iOS/macOS, and (per Apple's per-binary Keychain/
/// UserDefaults scoping) entirely separate storage from the iPhone app's
/// own copy, even though both are "the same app" conceptually.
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
        guard credentials != self.credentials else { return }
        UserDefaults.standard.set(credentials.deviceEUI, forKey: Key.deviceEUI)
        KeychainStore.set(credentials.apiID, forKey: Key.apiID)
        KeychainStore.set(credentials.apiKey, forKey: Key.apiKey)
        self.credentials = credentials
    }

    /// Clears saved credentials (e.g. the iPhone app un-pairing/resetting).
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
