import Foundation
import WatchConnectivity

/// Pushes SenseCAP credentials to the paired Apple Watch app (see
/// watchos/WeatherStation/Connectivity/WatchConnectivityManager.swift, the
/// receiving half of this pair) so the watch app never needs its own
/// onboarding UI — see watchos/README.md. Uses `updateApplicationContext`
/// rather than `sendMessage`/`transferUserInfo`: it only ever needs to
/// deliver the *latest* credentials, and unlike sendMessage it doesn't
/// require the watch to be reachable right now — WatchConnectivity delivers
/// the most recent context once the watch app next launches or the two
/// devices next sync.
///
/// `@MainActor`-isolated, like CredentialsStore itself (see
/// WeatherStationApp.swift, where `sync(_:)` is called from `.onChange`/
/// `.task`, both already on the main actor) — but WCSessionDelegate is an
/// Objective-C protocol WCSession calls back on arbitrary threads, so the
/// three delegate methods below are `nonisolated`, each hopping onto the
/// main actor via `Task { @MainActor in ... }` before touching
/// `lastSynced`/calling `pushContext()`. Capturing `self` here (rather than
/// a property) is what makes that legal without extra Sendable ceremony —
/// `self`'s type is already main-actor-isolated, which is exactly the
/// pattern Swift's concurrency checker expects for a main-actor type
/// satisfying a synchronous, off-main delegate protocol.
@MainActor
@Observable
final class WatchConnectivityManager: NSObject, WCSessionDelegate {
    private var lastSynced: Credentials?

    override init() {
        super.init()
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    /// Called whenever CredentialsStore's credentials change (see
    /// WeatherStationApp.swift's `.onChange`) — `nil` after a reset clears
    /// the watch's copy too.
    func sync(_ credentials: Credentials?) {
        lastSynced = credentials
        pushContext()
    }

    private func pushContext() {
        guard WCSession.isSupported(), WCSession.default.activationState == .activated else { return }
        guard let credentials = lastSynced else {
            try? WCSession.default.updateApplicationContext([:])
            return
        }
        try? WCSession.default.updateApplicationContext([
            "deviceEUI": credentials.deviceEUI,
            "apiID": credentials.apiID,
            "apiKey": credentials.apiKey,
        ])
    }

    nonisolated func session(_ session: WCSession, activationDidCompleteWith activationState: WCSessionActivationState, error: Error?) {
        // In case sync(_:) was called before activation finished (e.g. the
        // very first launch), push once activation completes.
        Task { @MainActor in
            self.pushContext()
        }
    }

    nonisolated func sessionDidBecomeInactive(_ session: WCSession) {}

    nonisolated func sessionDidDeactivate(_ session: WCSession) {
        // Required when switching between multiple paired watches.
        WCSession.default.activate()
    }

    nonisolated func sessionWatchStateDidChange(_ session: WCSession) {
        // The watch app was just installed, or a different watch got
        // paired — resend so it doesn't have to wait for the next
        // credentials change on the phone.
        Task { @MainActor in
            self.pushContext()
        }
    }
}
