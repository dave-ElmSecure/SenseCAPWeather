import WatchConnectivity
import XCTest
@testable import WeatherStation

/// Unlike ios/'s WatchConnectivityManager (see its own WeatherStationTests
/// counterpart's doc comment), this side's `applyContext(_:)` logic — pulled
/// out from an incoming `[String: Any]` context and validated before being
/// saved — is reachable via the public `WCSessionDelegate` method it's
/// wrapped in, without needing a real paired-device session. Passing
/// `WCSession.default` as the delegate call's `session` argument is safe:
/// neither delegate method reads anything from it other than what's already
/// covered by `session.receivedApplicationContext` in the activation path,
/// which this suite doesn't exercise.
@MainActor
final class WatchConnectivityManagerTests: XCTestCase {
    private var store: CredentialsStore!
    private var manager: WatchConnectivityManager!

    override func setUp() {
        super.setUp()
        store = CredentialsStore()
        store.clear()
        manager = WatchConnectivityManager(credentialsStore: store)
    }

    override func tearDown() {
        store.clear()
        super.tearDown()
    }

    /// `applyContext(_:)` hops onto `@MainActor` via `Task { @MainActor in
    /// ... }` before actually saving — even called from this already-
    /// main-actor test, that enqueues a job rather than running inline, so
    /// each test yields to let it run before asserting.
    private func yieldForPendingTask() async {
        await Task.yield()
        await Task.yield()
    }

    func testValidContextSavesCredentials() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [
            "deviceEUI": "EUI123", "apiID": "id", "apiKey": "key",
        ])
        await yieldForPendingTask()
        XCTAssertEqual(store.credentials, Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key"))
    }

    func testMissingFieldLeavesCredentialsUntouched() async {
        manager.session(WCSession.default, didReceiveApplicationContext: ["deviceEUI": "EUI123"])
        await yieldForPendingTask()
        XCTAssertNil(store.credentials)
    }

    func testEmptyStringFieldIsTreatedAsMissing() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [
            "deviceEUI": "", "apiID": "id", "apiKey": "key",
        ])
        await yieldForPendingTask()
        XCTAssertNil(store.credentials)
    }

    func testNonStringFieldIsTreatedAsMissing() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [
            "deviceEUI": 12345, "apiID": "id", "apiKey": "key",
        ])
        await yieldForPendingTask()
        XCTAssertNil(store.credentials)
    }

    func testEmptyContextClearsNothingButDoesNotCrash() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [:])
        await yieldForPendingTask()
        XCTAssertNil(store.credentials)
    }
}
