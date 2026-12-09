import Foundation

/// The three values needed to talk to SenseCAP (mirrors apache/config.ini's
/// [sensecap] section: device_eui, api_id, api_key, and ios/'s identical
/// struct). Unlike iOS/macOS, this app has no onboarding UI of its own —
/// these arrive from the paired iPhone app over WatchConnectivity (see
/// Connectivity/WatchConnectivityManager.swift) and are persisted here so
/// the watch keeps working (on cached readings' worth of setup, at least)
/// even when the phone isn't nearby.
struct Credentials: Equatable, Sendable {
    /// The SenseCAP device EUI identifying which station this app talks to.
    var deviceEUI: String
    /// SenseCAP application/API ID, used for HTTP Basic auth.
    var apiID: String
    /// SenseCAP API key, used for HTTP Basic auth.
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

    /// The currently-saved credentials, or nil if none have been received/
    /// saved yet (or `clear()` was called). Read-only from outside this
    /// class; only `save(_:)`/`clear()` may change it.
    private(set) var credentials: Credentials?

    /// Creates the store, loading any previously-saved credentials from
    /// UserDefaults/Keychain immediately.
    init() {
        // ScreenshotMode's credentials (Debug builds only, and only when the
        // screenshot script sets them) are used in memory, never saved.
        credentials = ScreenshotMode.credentials ?? Self.load()
    }

    /// Whether credentials have been received from the phone and are on file.
    var hasCredentials: Bool { credentials != nil }

    /// Persists `credentials` (device EUI to UserDefaults, API ID/key to the
    /// Keychain) and updates the in-memory `credentials` property to match.
    /// A no-op if `credentials` already matches what's saved, avoiding a
    /// redundant Keychain write on every duplicate WatchConnectivity sync.
    ///
    /// - Parameter credentials: The values to save.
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
        // The widgets' copy too, so they fall back to their setup placeholder.
        WidgetConfigStore.clear()
        credentials = nil
    }

    /// Loads a `Credentials` value from UserDefaults/Keychain, if a complete
    /// set is present.
    ///
    /// - Returns: The saved credentials, or nil if any of the three pieces
    ///   is missing or empty.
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
