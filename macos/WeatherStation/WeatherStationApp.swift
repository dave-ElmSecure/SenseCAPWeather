import SwiftUI

@main
struct WeatherStationApp: App {
    @State private var credentialsStore = CredentialsStore()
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
            // Mirrors ios/WeatherStation/WeatherStationApp.swift's .id(theme)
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
