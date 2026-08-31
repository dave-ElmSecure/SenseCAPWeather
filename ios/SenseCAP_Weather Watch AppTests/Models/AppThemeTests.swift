import SwiftUI
import XCTest
@testable import SenseCAP_Weather

/// Tests for AppTheme (Models/AppTheme.swift): its colorScheme mapping,
/// display labels, case completeness, and Identifiable conformance.
final class AppThemeTests: XCTestCase {
    /// .system must map to a nil colorScheme, telling SwiftUI to defer to the OS setting.
    func testSystemColorSchemeIsNil() {
        XCTAssertNil(AppTheme.system.colorScheme)
    }

    /// .light must map to ColorScheme.light.
    func testLightColorScheme() {
        XCTAssertEqual(AppTheme.light.colorScheme, .light)
    }

    /// .dark must map to ColorScheme.dark.
    func testDarkColorScheme() {
        XCTAssertEqual(AppTheme.dark.colorScheme, .dark)
    }

    /// Each case's `label` must match its expected human-readable name.
    func testLabels() {
        XCTAssertEqual(AppTheme.system.label, "System")
        XCTAssertEqual(AppTheme.light.label, "Light")
        XCTAssertEqual(AppTheme.dark.label, "Dark")
    }

    /// `allCases` must contain exactly the three expected theme cases.
    func testAllCasesArePresent() {
        XCTAssertEqual(Set(AppTheme.allCases), [.system, .light, .dark])
    }

    /// Every case's `id` (Identifiable conformance) must equal its raw string value.
    func testIdMatchesRawValue() {
        for theme in AppTheme.allCases {
            XCTAssertEqual(theme.id, theme.rawValue)
        }
    }
}
