import Foundation
import XCTest
@testable import SenseCAP_Weather

/// Tests for `RadarTileStore`'s handling of failed tile fetches: a failed
/// tile must not be fetched again straight away, and RainViewer's 429 "rate
/// limit exceeded" must pause every fetch for its Retry-After.
///
/// Without these, zooming the radar map could start a loop that never
/// ended. `RadarRenderer.canDraw` fetches each missing tile and redraws when
/// the fetch ends. If the fetch had failed, the redraw fetched it again
/// immediately. Once RainViewer started answering 429 (its limit is 500
/// tiles a minute per IP address), that loop kept the limit exceeded and
/// the radar blank for as long as the map was on screen.
@MainActor
final class RadarTileStoreTests: XCTestCase {
    /// Counts requests the stub server receives (from URL loading threads).
    private final class Counter: @unchecked Sendable {
        /// Guards `count`.
        private let lock = NSLock()
        /// Requests seen so far.
        private var count = 0
        /// Adds one request.
        func increment() { lock.lock(); count += 1; lock.unlock() }
        /// Requests seen so far.
        var value: Int { lock.lock(); defer { lock.unlock() }; return count }
    }

    /// A clock the test moves forward by hand (read by the store from URL
    /// loading threads).
    private final class Clock: @unchecked Sendable {
        /// Guards `time`.
        private let lock = NSLock()
        /// The current time.
        private var time = Date(timeIntervalSince1970: 1_000_000)
        /// The current time.
        var now: Date { lock.lock(); defer { lock.unlock() }; return time }
        /// Moves the clock forward `seconds`.
        func advance(_ seconds: TimeInterval) { lock.lock(); time += seconds; lock.unlock() }
    }

    /// The store's clock.
    private var clock = Clock()
    /// Requests the stub server has received.
    private var requests = Counter()
    /// The store under test, on the stub session and the test's clock.
    private var store: RadarTileStore!

    /// Two tiles to fetch (only their URLs matter to the stub server).
    private let tileA = RadarTileKey(template: "https://tiles.invalid/a/{z}/{x}/{y}.png", z: 6, x: 1, y: 2)
    private let tileB = RadarTileKey(template: "https://tiles.invalid/b/{z}/{x}/{y}.png", z: 6, x: 1, y: 2)

    override func setUp() {
        super.setUp()
        requests = Counter()
        let clock = Clock()
        self.clock = clock
        store = RadarTileStore(session: MockURLProtocol.makeSession()) { clock.now }
    }

    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        store = nil
        super.tearDown()
    }

    /// Makes the stub server answer every request with `status` and
    /// `headers`, counting the requests.
    private func serve(_ status: Int, headers: [String: String] = [:]) {
        let requests = requests
        MockURLProtocol.requestHandler = { _ in
            requests.increment()
            return (status, Data(), headers)
        }
    }

    /// Fetches `key` and waits for the fetch to end.
    private func fetchAndWait(_ key: RadarTileKey) {
        let done = expectation(description: "fetch ended")
        store.fetch(key) { done.fulfill() }
        wait(for: [done], timeout: 5)
    }

    /// Asks for `key` and checks that no request goes out and `done` is
    /// never called, as for a tile that's waiting to be retried.
    private func assertNotFetched(_ key: RadarTileKey, file: StaticString = #filePath, line: UInt = #line) {
        let before = requests.value
        let ended = expectation(description: "fetch ended")
        ended.isInverted = true
        store.fetch(key) { ended.fulfill() }
        wait(for: [ended], timeout: 0.3)
        XCTAssertEqual(requests.value, before, "a request went out", file: file, line: line)
    }

    /// A tile that failed isn't fetched again until `retryDelay` has passed,
    /// then it is.
    func testFailedTileWaitsBeforeRetry() {
        serve(500)
        fetchAndWait(tileA)
        XCTAssertEqual(requests.value, 1)

        assertNotFetched(tileA)
        clock.advance(RadarTileStore.retryDelay - 1)
        assertNotFetched(tileA)

        clock.advance(2)
        fetchAndWait(tileA)
        XCTAssertEqual(requests.value, 2)
    }

    /// A frame whose only tile failed isn't complete: failed tiles count as
    /// done, but at least one tile has to have loaded.
    func testFrameWithOnlyFailedTilesIsNotComplete() {
        serve(500)
        fetchAndWait(tileA)
        XCTAssertFalse(store.isComplete([tileA]), "nothing loaded")
    }

    /// `hasAll`, which decides whether the radar's "waiting" banner shows,
    /// is false while a tile has failed, and true when there's nothing to
    /// wait for.
    func testHasAllIsFalseForFailedTile() {
        serve(500)
        fetchAndWait(tileA)
        XCTAssertFalse(store.hasAll([tileA]))
        XCTAssertTrue(store.hasAll([]))
    }

    /// A 429 pauses every tile, not just the one that got it, for the
    /// Retry-After seconds it gives.
    func testRateLimitPausesAllFetchesForRetryAfter() {
        serve(429, headers: ["Retry-After": "120"])
        fetchAndWait(tileA)
        XCTAssertEqual(requests.value, 1)

        assertNotFetched(tileB)
        clock.advance(119)
        assertNotFetched(tileB)

        clock.advance(2)
        fetchAndWait(tileB)
        XCTAssertEqual(requests.value, 2)
    }

    /// A 429 without a usable Retry-After pauses for `rateLimitPause`.
    func testRateLimitWithoutRetryAfterUsesDefaultPause() {
        serve(429)
        fetchAndWait(tileA)

        clock.advance(RadarTileStore.rateLimitPause - 1)
        assertNotFetched(tileB)

        clock.advance(2)
        fetchAndWait(tileB)
        XCTAssertEqual(requests.value, 2)
    }
}
