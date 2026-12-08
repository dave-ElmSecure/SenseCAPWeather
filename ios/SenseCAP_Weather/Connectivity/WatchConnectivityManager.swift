import Foundation
import os
import WatchConnectivity

/// Pushes SenseCAP credentials and unit preferences to the paired Apple
/// Watch app (see `SenseCAP_Weather Watch App/Connectivity/WatchConnectivityManager.swift`,
/// the receiving half of this pair) so the watch app never needs its own
/// onboarding UI or unit picker — see the watch app's README
/// (`SenseCAP_Weather Watch App/README.md`). Uses
/// `updateApplicationContext` rather than `sendMessage`/`transferUserInfo`:
/// it only ever needs to deliver the *latest* state, and unlike
/// sendMessage it doesn't require the watch to be reachable right now —
/// WatchConnectivity delivers the most recent context once the watch app
/// next launches or the two devices next sync.
///
/// `updateApplicationContext` replaces the *entire* context dictionary on
/// every call — it isn't additive — so credentials and unit preferences
/// are tracked as two separate `lastSynced*` properties and merged into
/// one dictionary by `pushContext()` on every push, regardless of which
/// one actually changed. Pushing credentials alone (dropping whatever
/// units were last sent, or vice versa) would silently erase the other
/// half of the watch's copy.
///
/// Every push also carries a `sentAt` timestamp (see `context(...)`).
/// WatchConnectivity doesn't redeliver a context identical to the last one
/// sent, so without it a reinstalled watch app (which starts with no
/// received context) would never get the credentials back: the phone's
/// launch and watch-state-change pushes would match the previous context
/// and be dropped, leaving the watch on "Open SenseCAP Weather on your
/// iPhone" forever.
///
/// `@MainActor`-isolated, like CredentialsStore itself (see
/// SenseCAP_WeatherApp.swift, where `sync(credentials:)`/`sync(units:)` are
/// called from `.onChange`/`.task`, both already on the main actor) — but
/// WCSessionDelegate is an Objective-C protocol WCSession calls back on
/// arbitrary threads, so the three delegate methods below are
/// `nonisolated`, each hopping onto the main actor via
/// `Task { @MainActor in ... }` before touching `lastSynced*`/calling
/// `pushContext()`. Capturing `self` here (rather than a property) is what
/// makes that legal without extra Sendable ceremony — `self`'s type is
/// already main-actor-isolated, which is exactly the pattern Swift's
/// concurrency checker expects for a main-actor type satisfying a
/// synchronous, off-main delegate protocol.
@MainActor
@Observable
final class WatchConnectivityManager: NSObject, WCSessionDelegate {
    /// The most recently requested credentials to push (or nil, meaning
    /// "clear the watch's copy too"). Re-pushed by the delegate callbacks
    /// below whenever the session (re)activates.
    private var lastSyncedCredentials: Credentials?
    /// The most recently requested unit preferences to push.
    private var lastSyncedUnits = UnitPreferences.default

    /// Where failed pushes are logged (Console.app, subsystem = bundle ID).
    private static let logger = Logger(subsystem: Bundle.main.bundleIdentifier ?? "SenseCAP_Weather",
                                       category: "WatchConnectivity")

    /// Builds the application-context dictionary sent to the watch.
    ///
    /// - Parameters:
    ///   - credentials: The credentials to send, or nil to send none (the
    ///     watch then keeps whatever it already has).
    ///   - units: The unit preferences to send alongside them.
    ///   - sentAt: When this push is made. Sent as `sentAt` (seconds since
    ///     1970) so that every push differs from the last one; the watch
    ///     ignores the key.
    /// - Returns: `deviceEUI`/`apiID`/`apiKey` and the three unit keys when
    ///   `credentials` is non-nil, plus `sentAt` in every case.
    static func context(credentials: Credentials?, units: UnitPreferences, sentAt: Date) -> [String: Any] {
        var context: [String: Any] = ["sentAt": sentAt.timeIntervalSince1970]
        guard let credentials else { return context }
        context["deviceEUI"] = credentials.deviceEUI
        context["apiID"] = credentials.apiID
        context["apiKey"] = credentials.apiKey
        context["temperatureUnit"] = units.temperature.rawValue
        context["pressureUnit"] = units.pressure.rawValue
        context["speedUnit"] = units.speed.rawValue
        return context
    }

    override init() {
        super.init()
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    /// Called whenever CredentialsStore's credentials change (see
    /// SenseCAP_WeatherApp.swift's `.onChange`) — `nil` after a reset clears
    /// the watch's copy too.
    ///
    /// - Parameter credentials: The credentials to push, or nil to clear
    ///   the watch's copy.
    func sync(credentials: Credentials?) {
        lastSyncedCredentials = credentials
        pushContext()
    }

    /// Called whenever any of the three unit-preference `@AppStorage`
    /// values change (see SenseCAP_WeatherApp.swift's `.onChange`s).
    ///
    /// - Parameter units: The unit preferences to push.
    func sync(units: UnitPreferences) {
        lastSyncedUnits = units
        pushContext()
    }

    /// Sends `lastSyncedCredentials`/`lastSyncedUnits` to the paired watch
    /// via `updateApplicationContext`, if the session is supported and
    /// activated; a no-op otherwise (the delegate callbacks below retry
    /// once activation completes). A failure (e.g. no paired watch, or the
    /// watch app not installed) is logged rather than thrown: there's
    /// nothing the user can act on here, and the next push retries.
    private func pushContext() {
        guard WCSession.isSupported(), WCSession.default.activationState == .activated else { return }
        let session = WCSession.default
        do {
            try session.updateApplicationContext(
                Self.context(credentials: lastSyncedCredentials, units: lastSyncedUnits, sentAt: Date()))
        } catch {
            Self.logger.error("""
                updateApplicationContext failed (paired=\(session.isPaired), \
                watchAppInstalled=\(session.isWatchAppInstalled)): \(error.localizedDescription, privacy: .public)
                """)
        }
    }

    /// `WCSessionDelegate` callback: pushes the pending context once
    /// activation completes, in case `sync(credentials:)`/`sync(units:)`
    /// was called before then.
    ///
    /// - Parameters:
    ///   - session: The session that finished activating.
    ///   - activationState: The resulting activation state.
    ///   - error: An error describing why activation failed, if it did.
    nonisolated func session(_ session: WCSession, activationDidCompleteWith activationState: WCSessionActivationState, error: Error?) {
        // In case sync(credentials:)/sync(units:) was called before
        // activation finished (e.g. the very first launch), push once
        // activation completes.
        Task { @MainActor in
            self.pushContext()
        }
    }

    /// `WCSessionDelegate` callback: no action needed when the session
    /// becomes temporarily inactive.
    ///
    /// - Parameter session: The session that became inactive.
    nonisolated func sessionDidBecomeInactive(_ session: WCSession) {}

    /// `WCSessionDelegate` callback: reactivates the session, required when
    /// switching between multiple paired watches.
    ///
    /// - Parameter session: The session that deactivated.
    nonisolated func sessionDidDeactivate(_ session: WCSession) {
        // Required when switching between multiple paired watches.
        WCSession.default.activate()
    }

    /// `WCSessionDelegate` callback: re-pushes the pending context when the
    /// watch app state changes (freshly installed, or a different watch
    /// paired), so it doesn't have to wait for the next credentials/unit
    /// change on the phone.
    ///
    /// - Parameter session: The session reporting the watch-state change.
    nonisolated func sessionWatchStateDidChange(_ session: WCSession) {
        // The watch app was just installed, or a different watch got
        // paired — resend so it doesn't have to wait for the next
        // credentials/unit change on the phone.
        Task { @MainActor in
            self.pushContext()
        }
    }
}
