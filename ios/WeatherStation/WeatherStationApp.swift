import SwiftUI

/// App entry point: owns the top-level `@State` (credentials, watch sync,
/// theme) and picks between `OnboardingView` and `HomeView` based on whether
/// credentials are already on file.
@main
struct WeatherStationApp: App {
    /// Persisted SenseCAP credentials; also gates whether onboarding or the
    /// main app is shown.
    @State private var credentialsStore = CredentialsStore()
    /// Pushes credential changes to the paired Apple Watch app.
    @State private var watchConnectivity = WatchConnectivityManager()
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
            .environment(credentialsStore)
            .preferredColorScheme(theme.colorScheme)
            // Keeps the paired Apple Watch app's credentials in sync with
            // this app's own — fires on save() (onboarding) and clear()
            // (reset), and once more at launch in case the watch app
            // requests a resync (see WatchConnectivityManager). The watch
            // app has no onboarding UI of its own; see watchos/README.md.
            .onChange(of: credentialsStore.credentials) { _, newValue in
                watchConnectivity.sync(newValue)
            }
            .task {
                watchConnectivity.sync(credentialsStore.credentials)
            }
            // TabView(.page) (see HomeView) is backed by UIPageViewController,
            // whose own chrome (status bar, nav bar large-title text, the
            // page-backdrop, the page-control dots) is UIKit-native and reads
            // the *actual* trait collection, not SwiftUI's environment — so
            // switching themes while already running left that chrome stuck
            // on the device's real appearance even though preferredColorScheme
            // correctly updated pure-SwiftUI content (tile backgrounds) right
            // away. Giving the whole hierarchy a fresh identity keyed on the
            // theme forces SwiftUI to tear down and rebuild every hosting
            // controller from scratch under the new environment — the same
            // clean-slate path a fresh launch already took correctly —
            // instead of trying (and failing) to update the existing ones
            // in place.
            .id(theme)
        }
    }
}
