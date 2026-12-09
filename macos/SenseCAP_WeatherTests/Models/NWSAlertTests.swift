import XCTest
@testable import SenseCAP_Weather

/// Tests for NWSAlert (Models/NWSAlert.swift): reflow() of NWS's hard-wrapped
/// text, and normalize()'s field mapping, fallbacks, filtering
/// (cancellations, ended alerts, duplicates, malformed features) and
/// severity/start-time ordering — the same cases as apache/tests/
/// test__nws_alerts.py, so every platform shows the same alerts.
final class NWSAlertTests: XCTestCase {
    /// Fixed "now" for every test: 2026-12-08 20:00 UTC.
    private let now = ISO8601DateFormatter().date(from: "2026-12-08T20:00:00Z")!

    /// One alert feature as JSON, with defaults overridden by `props`
    /// (a value of NSNull removes the key).
    private func feature(_ props: [String: Any] = [:]) -> [String: Any] {
        var base: [String: Any] = [
            "id": "urn:oid:1", "event": "Wind Advisory", "headline": "Wind Advisory issued December 8",
            "severity": "Moderate", "messageType": "Alert",
            "onset": "2026-12-08T22:00:00+00:00", "ends": "2026-12-09T06:00:00+00:00",
            "expires": "2026-12-09T04:00:00+00:00", "senderName": "NWS Seattle WA",
            "areaDesc": "Western Whatcom County",
            "description": "* WHAT...South winds 25 to\n35 mph.\n\n* WHERE...Lowlands.",
            "instruction": "Use extra caution\nwhen driving.",
        ]
        for (key, value) in props {
            if value is NSNull { base.removeValue(forKey: key) } else { base[key] = value }
        }
        return ["properties": base]
    }

    /// Serializes features into an /alerts/active-shaped body.
    private func body(_ features: [Any]) -> Data {
        try! JSONSerialization.data(withJSONObject: ["features": features])
    }

    /// Single line breaks become spaces; blank-line breaks (even whitespace-only lines) stay as one blank line.
    func testReflowJoinsWrappedLinesAndKeepsParagraphs() {
        XCTAssertEqual(NWSAlert.reflow("Line one\r\ncontinues  here.\n\n\n\nSecond   paragraph\nends."),
                       "Line one continues here.\n\nSecond paragraph ends.")
        XCTAssertEqual(NWSAlert.reflow("a\n \nb\tc"), "a\n\nb c")
        XCTAssertEqual(NWSAlert.reflow(nil), "")
        XCTAssertEqual(NWSAlert.reflow("  \n "), "")
    }

    /// Every field comes from the documented NWS property, with text re-flowed.
    func testNormalizeMapsFields() {
        let alerts = NWSAlert.normalize(body([feature()]), now: now)
        XCTAssertEqual(alerts.count, 1)
        let alert = alerts[0]
        XCTAssertEqual(alert.event, "Wind Advisory")
        XCTAssertEqual(alert.severity, .moderate)
        XCTAssertEqual(alert.sender, "NWS Seattle WA")
        XCTAssertEqual(alert.area, "Western Whatcom County")
        XCTAssertEqual(alert.starts, ISO8601DateFormatter().date(from: "2026-12-08T22:00:00Z"))
        XCTAssertEqual(alert.ends, ISO8601DateFormatter().date(from: "2026-12-09T06:00:00Z"))
        XCTAssertEqual(alert.description, "* WHAT...South winds 25 to 35 mph.\n\n* WHERE...Lowlands.")
        XCTAssertEqual(alert.instruction, "Use extra caution when driving.")
    }

    /// Without onset/ends, effective and expires are used instead.
    func testNormalizeFallsBackToEffectiveAndExpires() {
        let alerts = NWSAlert.normalize(body([feature([
            "onset": NSNull(), "effective": "2026-12-08T19:00:00+00:00", "ends": NSNull(),
        ])]), now: now)
        XCTAssertEqual(alerts.first?.starts, ISO8601DateFormatter().date(from: "2026-12-08T19:00:00Z"))
        XCTAssertEqual(alerts.first?.ends, ISO8601DateFormatter().date(from: "2026-12-09T04:00:00Z"))
    }

    /// Cancellations, ended alerts, repeats and junk features are left out.
    func testNormalizeDropsCancelledEndedDuplicateAndMalformed() {
        let alerts = NWSAlert.normalize(body([
            feature(),
            feature(["id": "urn:oid:2"]),
            feature(["event": "Flood Watch", "messageType": "Cancel"]),
            feature(["event": "Frost Advisory", "ends": "2026-12-08T19:59:00+00:00"]),
            feature(["event": ""]),
            NSNull(), [String: Any](), ["properties": "nonsense"],
        ]), now: now)
        XCTAssertEqual(alerts.map(\.event), ["Wind Advisory"])
    }

    /// Most severe first; within a severity, earliest start; unrecognized severities rank as Unknown, last.
    func testNormalizeSortsBySeverityThenStart() {
        let alerts = NWSAlert.normalize(body([
            feature(["event": "B Minor", "headline": "1", "severity": "Minor"]),
            feature(["event": "Late Severe", "headline": "2", "severity": "Severe", "onset": "2026-12-09T01:00:00+00:00"]),
            feature(["event": "Odd", "headline": "3", "severity": "Bogus"]),
            feature(["event": "Early Severe", "headline": "4", "severity": "Severe", "onset": "2026-12-08T21:00:00+00:00"]),
            feature(["event": "Extreme", "headline": "5", "severity": "Extreme"]),
        ]), now: now)
        XCTAssertEqual(alerts.map(\.event), ["Extreme", "Early Severe", "Late Severe", "B Minor", "Odd"])
        XCTAssertEqual(alerts.last?.severity, .unknown)
    }

    /// A body that isn't a FeatureCollection gives no alerts rather than an error.
    func testNormalizeMalformedBodyYieldsNothing() {
        for text in ["", "[]", "{}", "{\"features\": null}", "not json"] {
            XCTAssertEqual(NWSAlert.normalize(Data(text.utf8), now: now), [], text)
        }
    }
}
