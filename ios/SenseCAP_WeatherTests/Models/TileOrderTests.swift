import XCTest
@testable import SenseCAP_Weather

/// Tests for `TileOrder` — the saved dashboard tile order's storage form,
/// sorting, and how a rearrangement is saved.
final class TileOrderTests: XCTestCase {
    /// Encoding then decoding returns the same IDs; "" means no custom order.
    func testEncodeDecodeRoundTrip() {
        let ids = ["4105", "air_quality", "4097"]
        XCTAssertEqual(TileOrder.decode(TileOrder.encode(ids)), ids)
        XCTAssertEqual(TileOrder.decode(""), [])
        XCTAssertEqual(TileOrder.decode("4097,,4105"), ["4097", "4105"])
    }

    /// With nothing saved, tiles follow the default order, Air Quality last.
    func testOrderedWithNothingSavedUsesDefaultOrder() {
        let ids = ["air_quality", "4105", "4097", "4113"]
        XCTAssertEqual(TileOrder.ordered(ids, saved: []), ["4097", "4113", "4105", "air_quality"])
    }

    /// Saved tiles come first in their saved order; unsaved ones follow
    /// in default order; saved IDs not on screen are ignored.
    func testOrderedFollowsSavedOrderThenDefault() {
        let ids = ["4097", "4113", "4105", "air_quality"]
        let saved = ["air_quality", "9999", "4105"]
        XCTAssertEqual(TileOrder.ordered(ids, saved: saved), ["air_quality", "4105", "4097", "4113"])
    }

    /// Saving a rearrangement keeps saved IDs that aren't on screen now.
    func testSavingKeepsOffscreenIDs() {
        let saved = ["4097", "air_quality", "4105"]
        XCTAssertEqual(
            TileOrder.saving(displayed: ["4105", "4097"], previouslySaved: saved),
            ["4105", "4097", "air_quality"]
        )
    }

    /// Hiding adds a tile once; showing removes it.
    func testSettingHidden() {
        XCTAssertEqual(TileOrder.settingHidden("4097", hidden: true, in: ["4105"]), ["4105", "4097"])
        XCTAssertEqual(TileOrder.settingHidden("4097", hidden: true, in: ["4097"]), ["4097"])
        XCTAssertEqual(TileOrder.settingHidden("4097", hidden: false, in: ["4097", "4105"]), ["4105"])
    }
}
