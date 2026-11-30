import MapKit
import XCTest
@testable import SenseCAP_Weather

/// Tests for the radar's Web Mercator tile maths (`RadarTiles`).
final class RadarTilesTests: XCTestCase {
    /// Tiles deeper than RainViewer's zoom 7 map to the right cell of their
    /// zoom-7 ancestor; shallower ones are their own source.
    func testSourceUpscalesPastMaxZoom() {
        let deep = RadarTiles.source(template: "t", z: 9, x: 83, y: 182)
        XCTAssertEqual(deep.key, RadarTileKey(template: "t", z: 7, x: 20, y: 45))
        XCTAssertEqual(deep.shift, 2)
        XCTAssertEqual(deep.subX, 3)
        XCTAssertEqual(deep.subY, 2)
        let shallow = RadarTiles.source(template: "t", z: 6, x: 10, y: 22)
        XCTAssertEqual(shallow.key, RadarTileKey(template: "t", z: 6, x: 10, y: 22))
        XCTAssertEqual(shallow.shift, 0)
    }

    /// One tile's own rect covers exactly that tile; the world at zoom 1 is
    /// four tiles.
    func testTilesInRect() {
        let rect = RadarTiles.mapRect(z: 6, x: 10, y: 22)
        XCTAssertEqual(RadarTiles.tiles(in: rect, z: 6).map { [$0.x, $0.y] }, [[10, 22]])
        XCTAssertEqual(RadarTiles.tiles(in: .world, z: 1).count, 4)
    }

    /// The scale that fits the whole world in one 256-point tile is zoom 0;
    /// each doubling adds a level.
    func testZoomForScale() {
        let base = MKZoomScale(256 / MKMapSize.world.width)
        XCTAssertEqual(RadarTiles.zoom(forScale: base), 0)
        XCTAssertEqual(RadarTiles.zoom(forScale: base * 64), 6)
    }

    /// A tile URL substitutes z/x/y into the frame template.
    func testKeyURL() {
        let key = RadarTileKey(template: "https://h/p/256/{z}/{x}/{y}/2/1_1.png", z: 7, x: 20, y: 45)
        XCTAssertEqual(key.url?.absoluteString, "https://h/p/256/7/20/45/2/1_1.png")
    }
}
