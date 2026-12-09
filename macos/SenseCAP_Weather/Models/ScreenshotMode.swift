import Foundation

/// A copy of ios/SenseCAP_Weather/Models/ScreenshotMode.swift.
/// Debug-only settings for taking App Store screenshots, read from
/// environment variables that `scripts/app_store_screenshots/` passes when it
/// launches the app in a simulator (or, on macOS, directly).
///
/// Every property is nil in Release builds (so in TestFlight and App Store
/// builds), and nil in Debug builds too unless its variable is set, so this
/// changes nothing in normal use. The variables:
///
/// - `SCREENSHOT_EUI`, `SCREENSHOT_API_ID`, `SCREENSHOT_API_KEY`: credentials
///   used in memory instead of the saved ones, so a fresh simulator skips
///   onboarding. Nothing is written to the Keychain or UserDefaults.
/// - `SCREENSHOT_LATITUDE`, `SCREENSHOT_LONGITUDE`, `SCREENSHOT_STATION_NAME`:
///   replace the station's SenseCAP position and name, so the forecasts,
///   alerts, air quality, Sun & Moon and radar show that place instead of
///   where the station really is. The readings themselves stay the station's.
/// - `SCREENSHOT_PAGE`: the page/tab to open on (0 dashboard, 1 forecast,
///   2 local forecast).
/// - `SCREENSHOT_SCROLL`: where to scroll the dashboard once readings load:
///   `cards` for the station cards (iOS/macOS); `derived` or `sunMoon` for
///   those rows on the watch.
/// - `SCREENSHOT_CHART`: a SenseCAP measurement ID whose history chart opens
///   once readings load, e.g. `4097` for temperature.
/// - `SCREENSHOT_WINDOW_SIZE` (macOS only): the window's content size in
///   points, as `WIDTHxHEIGHT`, e.g. `1260x780`.
enum ScreenshotMode {
    /// The value of environment variable `name`, trimmed, or nil if it's
    /// unset, empty, or this is a Release build.
    ///
    /// - Parameter name: The variable's name.
    /// - Returns: Its non-empty value in Debug builds, else nil.
    private static func value(_ name: String) -> String? {
        #if DEBUG
        let raw = ProcessInfo.processInfo.environment[name]?.trimmingCharacters(in: .whitespaces)
        return (raw?.isEmpty ?? true) ? nil : raw
        #else
        return nil
        #endif
    }

    /// Credentials from `SCREENSHOT_EUI`/`_API_ID`/`_API_KEY`, or nil unless
    /// all three are set.
    static var credentials: Credentials? {
        guard let eui = value("SCREENSHOT_EUI"), let apiID = value("SCREENSHOT_API_ID"),
              let apiKey = value("SCREENSHOT_API_KEY") else { return nil }
        return Credentials(deviceEUI: eui, apiID: apiID, apiKey: apiKey)
    }

    /// `info` with its position (and name, when `SCREENSHOT_STATION_NAME` is
    /// set) replaced by the screenshot location, or `info` unchanged when no
    /// valid `SCREENSHOT_LATITUDE`/`_LONGITUDE` pair is set.
    ///
    /// - Parameter info: The station's real SenseCAP position and name.
    /// - Returns: The info to use.
    static func deviceInfo(overriding info: DeviceInfo) -> DeviceInfo {
        guard let latitude = value("SCREENSHOT_LATITUDE").flatMap(Double.init),
              let longitude = value("SCREENSHOT_LONGITUDE").flatMap(Double.init),
              (-90...90).contains(latitude), (-180...180).contains(longitude) else { return info }
        return DeviceInfo(position: DevicePosition(latitude: latitude, longitude: longitude),
                          name: value("SCREENSHOT_STATION_NAME") ?? info.name)
    }

    /// The page/tab to open on (0, 1 or 2), or nil for the default.
    static var page: Int? {
        value("SCREENSHOT_PAGE").flatMap(Int.init).flatMap { (0...2).contains($0) ? $0 : nil }
    }

    /// Where to scroll once readings load (`cards`, `derived`, `sunMoon`), or nil.
    static var scrollTarget: String? { value("SCREENSHOT_SCROLL") }

    /// The measurement ID whose chart opens once readings load, or nil.
    static var chartMeasurementID: String? { value("SCREENSHOT_CHART") }

    /// The window content size from `SCREENSHOT_WINDOW_SIZE`, or nil.
    static var windowSize: CGSize? {
        guard let parts = value("SCREENSHOT_WINDOW_SIZE")?.lowercased().split(separator: "x"),
              parts.count == 2, let width = Double(parts[0]), let height = Double(parts[1]),
              width > 0, height > 0 else { return nil }
        return CGSize(width: width, height: height)
    }
}
