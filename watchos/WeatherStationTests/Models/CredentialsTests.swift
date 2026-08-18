import XCTest
@testable import WeatherStation

final class CredentialsStoreTests: XCTestCase {
    override func setUp() {
        super.setUp()
        CredentialsStore().clear() // ensure a clean slate regardless of prior test runs
    }

    override func tearDown() {
        CredentialsStore().clear()
        super.tearDown()
    }

    func testFreshStoreHasNoCredentials() {
        let store = CredentialsStore()
        XCTAssertFalse(store.hasCredentials)
        XCTAssertNil(store.credentials)
    }

    func testSaveThenReloadPersistsCredentials() {
        let store = CredentialsStore()
        let credentials = Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key")
        store.save(credentials)

        let reloaded = CredentialsStore()
        XCTAssertEqual(reloaded.credentials, credentials)
        XCTAssertTrue(reloaded.hasCredentials)
    }

    func testSavingTheSameCredentialsTwiceIsANoOp() {
        let store = CredentialsStore()
        let credentials = Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key")
        store.save(credentials)
        store.save(credentials) // should not crash or corrupt state
        XCTAssertEqual(store.credentials, credentials)
    }

    func testClearRemovesCredentials() {
        let store = CredentialsStore()
        store.save(Credentials(deviceEUI: "EUI123", apiID: "id", apiKey: "key"))
        store.clear()

        XCTAssertNil(store.credentials)
        let reloaded = CredentialsStore()
        XCTAssertFalse(reloaded.hasCredentials)
    }
}
