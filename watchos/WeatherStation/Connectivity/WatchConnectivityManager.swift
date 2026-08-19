import Foundation
import WatchConnectivity

/// Receives SenseCAP credentials pushed from the paired iPhone app (see
/// ios/WeatherStation/Connectivity/WatchConnectivityManager.swift, the
/// sending half of this pair) and saves them into this app's own
/// CredentialsStore. This app has no onboarding UI of its own — see
/// Models/Credentials.swift's doc comment and watchos/README.md for why.
///
/// `@MainActor`-isolated, like CredentialsStore itself — but WCSessionDelegate
/// is an Objective-C protocol WCSession calls back on arbitrary threads, so
/// its two methods are `nonisolated`: each extracts plain Sendable strings
/// from the untyped context dictionary synchronously (safe from any thread),
/// then hops onto the main actor via `Task { @MainActor in ... }` to touch
/// `credentialsStore` — the standard pattern for a main-actor type
/// conforming to a synchronous, off-main delegate protocol.
@MainActor
@Observable
final class WatchConnectivityManager: NSObject, WCSessionDelegate {
    /// The store credentials received over WatchConnectivity are saved into.
    private let credentialsStore: CredentialsStore

    /// Creates the manager and activates the WatchConnectivity session.
    ///
    /// - Parameter credentialsStore: The store to save received credentials into.
    init(credentialsStore: CredentialsStore) {
        self.credentialsStore = credentialsStore
        super.init()
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    /// Activation can complete after the session already has a buffered
    /// context from before this delegate was attached (e.g. the phone sent
    /// credentials while the watch app wasn't running) — apply it here too,
    /// not just in didReceiveApplicationContext, so that case isn't missed.
    ///
    /// - Parameters:
    ///   - session: The session that finished activating.
    ///   - activationState: The resulting activation state.
    ///   - error: An error describing why activation failed, if it did.
    nonisolated func session(_ session: WCSession, activationDidCompleteWith activationState: WCSessionActivationState, error: Error?) {
        applyContext(session.receivedApplicationContext)
    }

    /// `WCSessionDelegate` callback: applies a freshly-pushed application context.
    ///
    /// - Parameters:
    ///   - session: The session that received the context.
    ///   - applicationContext: The dictionary pushed by the phone app's
    ///     `updateApplicationContext` call.
    nonisolated func session(_ session: WCSession, didReceiveApplicationContext applicationContext: [String: Any]) {
        applyContext(applicationContext)
    }

    /// Extracts and saves credentials from a WatchConnectivity application
    /// context dictionary, if it contains a complete, non-empty set.
    ///
    /// - Parameter context: The raw application-context dictionary, as sent
    ///   by the phone app (expected keys: "deviceEUI", "apiID", "apiKey").
    nonisolated private func applyContext(_ context: [String: Any]) {
        guard
            let deviceEUI = context["deviceEUI"] as? String, !deviceEUI.isEmpty,
            let apiID = context["apiID"] as? String, !apiID.isEmpty,
            let apiKey = context["apiKey"] as? String, !apiKey.isEmpty
        else {
            return
        }
        let credentials = Credentials(deviceEUI: deviceEUI, apiID: apiID, apiKey: apiKey)
        Task { @MainActor in
            self.credentialsStore.save(credentials)
        }
    }
}
