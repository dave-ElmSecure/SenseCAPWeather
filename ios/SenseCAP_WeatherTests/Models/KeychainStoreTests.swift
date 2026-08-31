import XCTest
@testable import SenseCAP_Weather

/// Tests for KeychainStore (Models/KeychainStore.swift), exercised against
/// the real Keychain under a dedicated test key that's cleaned up after
/// each test: set/get/delete round trips, overwrite behavior, and
/// deleting a key that was never set.
final class KeychainStoreTests: XCTestCase {
    /// The dedicated Keychain account name used by every test in this class.
    private let key = "com.sensecap-weather.tests.keychain-key"

    /// Deletes the test key so no test leaves state behind for the next run.
    override func tearDown() {
        KeychainStore.delete(forKey: key)
        super.tearDown()
    }

    /// Reading a key with nothing stored under it must return nil.
    func testGetReturnsNilWhenNothingStored() {
        KeychainStore.delete(forKey: key)
        XCTAssertNil(KeychainStore.get(forKey: key))
    }

    /// A value written with set() must read back unchanged via get().
    func testSetThenGetRoundTrips() {
        KeychainStore.set("secret-value", forKey: key)
        XCTAssertEqual(KeychainStore.get(forKey: key), "secret-value")
    }

    /// A second set() call for the same key must overwrite the first value.
    func testSetOverwritesExistingValue() {
        KeychainStore.set("first", forKey: key)
        KeychainStore.set("second", forKey: key)
        XCTAssertEqual(KeychainStore.get(forKey: key), "second")
    }

    /// delete() must remove a previously-set value, so a later get() returns nil.
    func testDeleteRemovesValue() {
        KeychainStore.set("value", forKey: key)
        KeychainStore.delete(forKey: key)
        XCTAssertNil(KeychainStore.get(forKey: key))
    }

    /// Deleting a key that was never set must not throw or crash.
    func testDeletingNonexistentKeyDoesNotThrowOrCrash() {
        KeychainStore.delete(forKey: "com.sensecap-weather.tests.never-set")
    }
}
