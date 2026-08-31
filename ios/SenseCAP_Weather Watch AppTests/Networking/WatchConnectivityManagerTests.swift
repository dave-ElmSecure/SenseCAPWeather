import WatchConnectivity
import XCTest
@testable import SenseCAP_Weather

/// Unlike ios/'s WatchConnectivityManager (see its own SenseCAP_WeatherTests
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
    /// The store credentials are saved into by `manager` under test.
    private var store: CredentialsStore!
    /// The manager under test.
    private var manager: WatchConnectivityManager!

    /// Creates a cleared CredentialsStore and a WatchConnectivityManager wired to it for each test.
    override func setUp() {
        super.setUp()
        store = CredentialsStore()
        store.clear()
        manager = WatchConnectivityManager(credentialsStore: store)
    }

    /// Clears the store, and any unit preferences a test wrote directly to
    /// UserDefaults.standard, after each test so no test leaves state
    /// behind for the next.
    override func tearDown() {
        store.clear()
        let defaults = UserDefaults.standard
        defaults.removeObject(forKey: UnitPreferenceKeys.temperature)
        defaults.removeObject(forKey: UnitPreferenceKeys.pressure)
        defaults.removeObject(forKey: UnitPreferenceKeys.speed)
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

    /// A context with all three required fields present and non-empty must be saved into the store.
    func testValidContextSavesCredentials() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [
            "deviceEUI": "EUI123", "apiID": "id", "apiKey": "key",
        ])
        await yieldForPendingTask()
        XCTAssertEqual(store.credentials, Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key"))
    }

    /// A context missing a required field must leave the store's credentials untouched (still nil).
    func testMissingFieldLeavesCredentialsUntouched() async {
        manager.session(WCSession.default, didReceiveApplicationContext: ["deviceEUI": "EUI123"])
        await yieldForPendingTask()
        XCTAssertNil(store.credentials)
    }

    /// A context with an empty-string field must be treated the same as a missing field — no save.
    func testEmptyStringFieldIsTreatedAsMissing() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [
            "deviceEUI": "", "apiID": "id", "apiKey": "key",
        ])
        await yieldForPendingTask()
        XCTAssertNil(store.credentials)
    }

    /// A context with a non-string value for a required field must be treated as missing — no save.
    func testNonStringFieldIsTreatedAsMissing() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [
            "deviceEUI": 12345, "apiID": "id", "apiKey": "key",
        ])
        await yieldForPendingTask()
        XCTAssertNil(store.credentials)
    }

    /// An entirely empty context must not crash and must not save anything.
    func testEmptyContextClearsNothingButDoesNotCrash() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [:])
        await yieldForPendingTask()
        XCTAssertNil(store.credentials)
    }

    /// A context with valid unit-preference fields must write each straight
    /// to UserDefaults.standard under UnitPreferenceKeys, independent of
    /// whether credentials were also present/valid.
    func testValidUnitPreferencesAreSaved() async {
        manager.session(WCSession.default, didReceiveApplicationContext: [
            "deviceEUI": "EUI123", "apiID": "id", "apiKey": "key",
            "temperatureUnit": "celsius", "pressureUnit": "hPa", "speedUnit": "kph",
        ])
        await yieldForPendingTask()
        let defaults = UserDefaults.standard
        XCTAssertEqual(defaults.string(forKey: UnitPreferenceKeys.temperature), "celsius")
        XCTAssertEqual(defaults.string(forKey: UnitPreferenceKeys.pressure), "hPa")
        XCTAssertEqual(defaults.string(forKey: UnitPreferenceKeys.speed), "kph")
    }

    /// An unrecognized raw value for one unit preference must be ignored
    /// (leaving whatever was previously stored, or nothing) rather than
    /// saved as garbage.
    func testUnrecognizedUnitPreferenceIsIgnored() async {
        manager.session(WCSession.default, didReceiveApplicationContext: ["temperatureUnit": "kelvin"])
        await yieldForPendingTask()
        XCTAssertNil(UserDefaults.standard.string(forKey: UnitPreferenceKeys.temperature))
    }
}
