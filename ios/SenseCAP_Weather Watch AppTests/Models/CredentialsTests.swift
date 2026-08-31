import XCTest
@testable import SenseCAP_Weather

/// Tests for CredentialsStore (Models/Credentials.swift), exercised against
/// the real Keychain/UserDefaults (cleared before and after each test):
/// the fresh-store default state, save-then-reload persistence across
/// instances, the save()-is-a-no-op-when-unchanged guard specific to this
/// app's CredentialsStore, and clear()'s removal behavior.
final class CredentialsStoreTests: XCTestCase {
    /// Clears any credentials left over from a previous test run before each test starts.
    override func setUp() {
        super.setUp()
        CredentialsStore().clear() // ensure a clean slate regardless of prior test runs
    }

    /// Clears credentials after each test so no test leaves state behind for the next.
    override func tearDown() {
        CredentialsStore().clear()
        super.tearDown()
    }

    /// A freshly-constructed store with nothing saved must report hasCredentials == false and credentials == nil.
    func testFreshStoreHasNoCredentials() {
        let store = CredentialsStore()
        XCTAssertFalse(store.hasCredentials)
        XCTAssertNil(store.credentials)
    }

    /// Credentials saved by one store instance must be visible (identical) from a freshly-constructed second instance.
    func testSaveThenReloadPersistsCredentials() {
        let store = CredentialsStore()
        let credentials = Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key")
        store.save(credentials)

        let reloaded = CredentialsStore()
        XCTAssertEqual(reloaded.credentials, credentials)
        XCTAssertTrue(reloaded.hasCredentials)
    }

    /// Calling save() twice with identical credentials must not crash or corrupt state — exercises the "unchanged? skip the write" guard save() uses on this platform.
    func testSavingTheSameCredentialsTwiceIsANoOp() {
        let store = CredentialsStore()
        let credentials = Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key")
        store.save(credentials)
        store.save(credentials) // should not crash or corrupt state
        XCTAssertEqual(store.credentials, credentials)
    }

    /// clear() must remove credentials both from the in-memory instance and from persisted storage seen by a new instance.
    func testClearRemovesCredentials() {
        let store = CredentialsStore()
        store.save(Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key"))
        store.clear()

        XCTAssertNil(store.credentials)
        let reloaded = CredentialsStore()
        XCTAssertFalse(reloaded.hasCredentials)
    }
}
