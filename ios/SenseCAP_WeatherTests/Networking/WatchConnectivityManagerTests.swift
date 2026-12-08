import XCTest
@testable import SenseCAP_Weather

/// `WatchConnectivityManager`'s only logic separable from live `WCSession`
/// state is the context dictionary it builds (`context(credentials:units:sentAt:)`),
/// tested below. Beyond that, `sync(credentials:)`/`sync(units:)` go
/// straight to `WCSession.default.updateApplicationContext`, and the
/// delegate callbacks only matter with a real paired watch — session
/// activation/reachability/actual context delivery requires a real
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

    /// The context carries the credentials and units under the keys the
    /// watch's `applyContext` reads.
    func testContextCarriesCredentialsAndUnits() {
        let units = UnitPreferences(temperature: .celsius, pressure: .hPa, speed: .knots)
        let context = WatchConnectivityManager.context(
            credentials: Credentials(deviceEUI: "EUI", apiID: "id", apiKey: "key"), units: units,
            sentAt: Date(timeIntervalSince1970: 100))
        XCTAssertEqual(context["deviceEUI"] as? String, "EUI")
        XCTAssertEqual(context["apiID"] as? String, "id")
        XCTAssertEqual(context["apiKey"] as? String, "key")
        XCTAssertEqual(context["temperatureUnit"] as? String, TemperatureUnit.celsius.rawValue)
        XCTAssertEqual(context["pressureUnit"] as? String, PressureUnit.hPa.rawValue)
        XCTAssertEqual(context["speedUnit"] as? String, SpeedUnit.knots.rawValue)
        XCTAssertEqual(context["sentAt"] as? TimeInterval, 100)
    }

    /// The bug: two pushes of the same credentials must still differ, or
    /// WatchConnectivity drops the second and a reinstalled watch app never
    /// receives them.
    func testRepeatedPushesOfSameCredentialsDiffer() {
        let credentials = Credentials(deviceEUI: "EUI", apiID: "id", apiKey: "key")
        let first = WatchConnectivityManager.context(credentials: credentials, units: .default,
                                                     sentAt: Date(timeIntervalSince1970: 100))
        let second = WatchConnectivityManager.context(credentials: credentials, units: .default,
                                                      sentAt: Date(timeIntervalSince1970: 101))
        XCTAssertFalse(NSDictionary(dictionary: first).isEqual(to: second))
    }

    /// With no credentials, only the timestamp is sent.
    func testContextWithoutCredentials() {
        let context = WatchConnectivityManager.context(credentials: nil, units: .default,
                                                       sentAt: Date(timeIntervalSince1970: 5))
        XCTAssertEqual(context.count, 1)
        XCTAssertEqual(context["sentAt"] as? TimeInterval, 5)
    }
}
