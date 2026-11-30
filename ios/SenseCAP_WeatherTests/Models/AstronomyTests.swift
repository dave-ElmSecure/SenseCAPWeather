import XCTest
@testable import SenseCAP_Weather

/// Tests for `Astronomy` — the same almanac checks as
/// apache/tests/test__astronomy.py, so the two implementations stay in step.
final class AstronomyTests: XCTestCase {
    /// Seattle's calendar.
    private var seattle: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: "America/Los_Angeles")!
        return c
    }

    /// Local noon on a date in `calendar`.
    private func noon(_ y: Int, _ m: Int, _ d: Int, _ calendar: Calendar) -> Date {
        calendar.date(from: DateComponents(year: y, month: m, day: d, hour: 12))!
    }

    /// Minutes past local midnight.
    private func minutes(_ date: Date?, _ calendar: Calendar) -> Int {
        let c = calendar.dateComponents([.hour, .minute], from: date!)
        return c.hour! * 60 + c.minute!
    }

    /// USNO: Seattle 2026-06-21 sunrise 05:11, sunset 21:11 (within 3 minutes).
    func testSeattleSummerSolstice() {
        let s = Astronomy.summary(latitude: 47.6062, longitude: -122.3321, now: noon(2026, 6, 21, seattle), calendar: seattle)
        XCTAssertEqual(Double(minutes(s.sun.rise, seattle)), 5 * 60 + 11, accuracy: 3)
        XCTAssertEqual(Double(minutes(s.sun.set, seattle)), 21 * 60 + 11, accuracy: 3)
    }

    /// Svalbard: polar day in June, polar night in December.
    func testPolarDayAndNight() {
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = TimeZone(identifier: "UTC")!
        let summer = Astronomy.summary(latitude: 78.2, longitude: 15.6, now: noon(2026, 6, 21, utc), calendar: utc)
        XCTAssertTrue(summer.sun.upAllDay)
        XCTAssertEqual(summer.dayLengthSeconds, 86400)
        let winter = Astronomy.summary(latitude: 78.2, longitude: 15.6, now: noon(2026, 12, 21, utc), calendar: utc)
        XCTAssertTrue(winter.sun.downAllDay)
        XCTAssertEqual(winter.dayLengthSeconds, 0)
    }

    /// 2024-04-23 23:49 UTC was a full moon; 2024-04-08 18:21 UTC new.
    func testPhases() {
        let full = Astronomy.moonPhase(at: Date(timeIntervalSince1970: 1713916140))
        XCTAssertEqual(full.name, "Full Moon")
        XCTAssertGreaterThan(full.illumination, 0.99)
        let new = Astronomy.moonPhase(at: Date(timeIntervalSince1970: 1712600460))
        XCTAssertEqual(new.name, "New Moon")
        XCTAssertLessThan(new.illumination, 0.01)
        let next = Astronomy.nextPhase(after: Date(timeIntervalSince1970: 1712707200), targetElongation: 180)
        XCTAssertEqual(next.timeIntervalSince1970, 1713916140, accuracy: 3600)
    }

    /// On a full-moon day the Moon rises within an hour of sunset.
    func testFullMoonRisesAtSunset() {
        let s = Astronomy.summary(latitude: 47.6062, longitude: -122.3321, now: noon(2024, 4, 23, seattle), calendar: seattle)
        XCTAssertLessThan(abs(s.moon.rise!.timeIntervalSince(s.sun.set!)), 3600)
    }
}
