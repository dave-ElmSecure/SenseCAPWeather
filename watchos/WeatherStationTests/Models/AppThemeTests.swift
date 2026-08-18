import SwiftUI
import XCTest
@testable import WeatherStation

final class AppThemeTests: XCTestCase {
    func testSystemColorSchemeIsNil() {
        XCTAssertNil(AppTheme.system.colorScheme)
    }

    func testLightColorScheme() {
        XCTAssertEqual(AppTheme.light.colorScheme, .light)
    }

    func testDarkColorScheme() {
        XCTAssertEqual(AppTheme.dark.colorScheme, .dark)
    }

    func testLabels() {
        XCTAssertEqual(AppTheme.system.label, "System")
        XCTAssertEqual(AppTheme.light.label, "Light")
        XCTAssertEqual(AppTheme.dark.label, "Dark")
    }

    func testAllCasesArePresent() {
        XCTAssertEqual(Set(AppTheme.allCases), [.system, .light, .dark])
    }

    func testIdMatchesRawValue() {
        for theme in AppTheme.allCases {
            XCTAssertEqual(theme.id, theme.rawValue)
        }
    }
}
