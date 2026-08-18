import XCTest
@testable import WeatherStation

final class KeychainStoreTests: XCTestCase {
    private let key = "com.weatherstation.tests.keychain-key"

    override func tearDown() {
        KeychainStore.delete(forKey: key)
        super.tearDown()
    }

    func testGetReturnsNilWhenNothingStored() {
        KeychainStore.delete(forKey: key)
        XCTAssertNil(KeychainStore.get(forKey: key))
    }

    func testSetThenGetRoundTrips() {
        KeychainStore.set("secret-value", forKey: key)
        XCTAssertEqual(KeychainStore.get(forKey: key), "secret-value")
    }

    func testSetOverwritesExistingValue() {
        KeychainStore.set("first", forKey: key)
        KeychainStore.set("second", forKey: key)
        XCTAssertEqual(KeychainStore.get(forKey: key), "second")
    }

    func testDeleteRemovesValue() {
        KeychainStore.set("value", forKey: key)
        KeychainStore.delete(forKey: key)
        XCTAssertNil(KeychainStore.get(forKey: key))
    }

    func testDeletingNonexistentKeyDoesNotThrowOrCrash() {
        KeychainStore.delete(forKey: "com.weatherstation.tests.never-set")
    }
}
