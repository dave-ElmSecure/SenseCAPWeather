import SwiftUI

/// App entry point: owns the top-level `@State` (credentials, watch sync,
/// theme) and picks between `OnboardingView` and `HomeView` based on whether
/// credentials are already on file.
@main
struct SenseCAP_WeatherApp: App {
    /// Persisted SenseCAP credentials; also gates whether onboarding or the
    /// main app is shown.
    @State private var credentialsStore = CredentialsStore()
    /// Pushes credential changes to the paired Apple Watch app.
    @State private var watchConnectivity = WatchConnectivityManager()
    /// The user's chosen display theme, persisted under the "appTheme" key.
    @AppStorage("appTheme") private var theme = AppTheme.system
    /// The user's chosen display units — see UnitPreferences.swift. Declared
    /// here (in addition to DashboardView, where they're actually edited)
    /// so this scene can push them to the watch via `.onChange` below,
    /// the same way it already does for `credentialsStore.credentials`.
    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.pressure) private var pressureUnit = UnitPreferenceKeys.defaultPressure
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed

    /// The three `@AppStorage` unit values above, bundled for
    /// `WatchConnectivityManager.sync(units:)`.
    private var unitPreferences: UnitPreferences {
        UnitPreferences(temperature: temperatureUnit, pressure: pressureUnit, speed: speedUnit)
    }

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
            // app has no onboarding UI of its own; see the watch app's README (`SenseCAP_Weather Watch App/README.md`).
            .onChange(of: credentialsStore.credentials) { _, newValue in
                watchConnectivity.sync(credentials: newValue)
            }
            // Keeps the watch app's unit preferences in sync with this
            // app's own, the same way the credentials .onChange above does
            // — it has no unit picker of its own; see the watch app's README (`SenseCAP_Weather Watch App/README.md`).
            .onChange(of: unitPreferences) { _, newValue in
                watchConnectivity.sync(units: newValue)
            }
            .task {
                watchConnectivity.sync(credentials: credentialsStore.credentials)
                watchConnectivity.sync(units: unitPreferences)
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
