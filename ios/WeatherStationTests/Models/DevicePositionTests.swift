import XCTest
@testable import WeatherStation

final class DevicePositionTests: XCTestCase {
    func testStoresLatitudeAndLongitude() {
        let position = DevicePosition(latitude: 47.6, longitude: -122.3)
        XCTAssertEqual(position.latitude, 47.6)
        XCTAssertEqual(position.longitude, -122.3)
    }

    func testDeviceInfoNameCanBeNil() {
        let info = DeviceInfo(position: DevicePosition(latitude: 1, longitude: 2), name: nil)
        XCTAssertNil(info.name)
    }

    func testDeviceInfoCarriesName() {
        let info = DeviceInfo(position: DevicePosition(latitude: 1, longitude: 2), name: "Backyard")
        XCTAssertEqual(info.name, "Backyard")
    }
}
