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
    private let credentialsStore: CredentialsStore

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
    nonisolated func session(_ session: WCSession, activationDidCompleteWith activationState: WCSessionActivationState, error: Error?) {
        applyContext(session.receivedApplicationContext)
    }

    nonisolated func session(_ session: WCSession, didReceiveApplicationContext applicationContext: [String: Any]) {
        applyContext(applicationContext)
    }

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
