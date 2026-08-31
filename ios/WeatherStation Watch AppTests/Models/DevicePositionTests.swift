import XCTest
@testable import SenseCAP_Weather

/// Tests for DevicePosition/DeviceInfo (Models/DevicePosition.swift):
/// simple field storage plus DeviceInfo's optional-name handling.
final class DevicePositionTests: XCTestCase {
    /// A DevicePosition must store its latitude/longitude exactly as given.
    func testStoresLatitudeAndLongitude() {
        let position = DevicePosition(latitude: 47.6, longitude: -122.3)
        XCTAssertEqual(position.latitude, 47.6)
        XCTAssertEqual(position.longitude, -122.3)
    }

    /// A DeviceInfo built with name: nil must report a nil name (SenseCAP has none on file).
    func testDeviceInfoNameCanBeNil() {
        let info = DeviceInfo(position: DevicePosition(latitude: 1, longitude: 2), name: nil)
        XCTAssertNil(info.name)
    }

    /// A DeviceInfo built with an explicit name must carry it through unchanged.
    func testDeviceInfoCarriesName() {
        let info = DeviceInfo(position: DevicePosition(latitude: 1, longitude: 2), name: "Backyard")
        XCTAssertEqual(info.name, "Backyard")
    }
}
