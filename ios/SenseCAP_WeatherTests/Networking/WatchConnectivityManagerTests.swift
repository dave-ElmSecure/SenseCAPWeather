import XCTest
@testable import SenseCAP_Weather

/// `WatchConnectivityManager` has no logic separable from live `WCSession`
/// state — `sync(credentials:)`/`sync(units:)` go straight to
/// `WCSession.default.updateApplicationContext`, and the delegate callbacks
/// only matter with a real paired watch/simulator pairing. There's nothing
/// here a unit test can meaningfully assert beyond "doesn't crash" —
/// session activation/reachability/actual context delivery requires a real
/// device pairing, same as this repo's existing rationale for not testing
/// other platform-runtime-dependent code (see e.g. ios/README.md's "Apple
/// Watch companion"). This is a deliberate scope limit, not an oversight.
@MainActor
final class WatchConnectivityManagerTests: XCTestCase {
    /// Constructing a manager and calling sync() with credentials/units, including nil credentials, must not crash.
    func testInitAndSyncDoNotCrash() {
        let manager = WatchConnectivityManager()
        manager.sync(credentials: Credentials(deviceEUI: "EUI", apiID: "id", apiKey: "key"))
        manager.sync(units: .default)
        manager.sync(credentials: nil)
    }
}
