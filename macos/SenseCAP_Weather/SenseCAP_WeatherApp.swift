import SwiftUI

/// App entry point: owns the top-level `@State` (credentials, theme) and
/// picks between `OnboardingView` and `HomeView` based on whether
/// credentials are already on file. Unlike the iOS app, there's no
/// `WatchConnectivityManager` here — macOS has no paired Apple Watch to
/// push credentials to.
@main
struct SenseCAP_WeatherApp: App {
    /// Persisted SenseCAP credentials; also gates whether onboarding or the
    /// main app is shown.
    @State private var credentialsStore = CredentialsStore()
    /// The user's chosen display theme, persisted under the "appTheme" key.
    @AppStorage("appTheme") private var theme = AppTheme.system

    var body: some Scene {
        WindowGroup {
            Group {
                if credentialsStore.hasCredentials {
                    HomeView()
                } else {
                    OnboardingView()
                }
            }
            .frame(minWidth: 640, minHeight: 560)
            .environment(credentialsStore)
            .preferredColorScheme(theme.colorScheme)
            // Mirrors ios/SenseCAP_Weather/SenseCAP_WeatherApp.swift's .id(theme)
            // fix — a theme change while already running needs the whole
            // hierarchy rebuilt fresh for every AppKit-bridged piece of
            // chrome to reliably pick it up, the same clean-slate path a
            // fresh launch already takes. HomeView here doesn't have the
            // specific TabView(.page)/UIPageViewController bug that made
            // this necessary on iOS (macOS's plain TabView has no such
            // issue), but there's no reason to trust NSTabView not to have
            // some AppKit-bridging quirk of its own — keeping this is cheap
            // insurance for the same class of problem.
            .id(theme)
        }
    }
}
