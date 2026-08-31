import SwiftUI

/// App entry point: owns the top-level `@State` (credentials, WatchConnectivity
/// receiver, theme) and picks between `PairingPlaceholderView` and
/// `DashboardView` based on whether credentials have arrived from the phone yet.
@main
struct SenseCAP_WeatherApp: App {
    /// Persisted SenseCAP credentials (received over WatchConnectivity);
    /// also gates whether the pairing placeholder or the dashboard is shown.
    @State private var credentialsStore: CredentialsStore
    /// Receives credential pushes from the paired iPhone app and saves them
    /// into `credentialsStore`.
    @State private var connectivity: WatchConnectivityManager
    /// The user's chosen display theme, persisted under the "appTheme" key.
    @AppStorage("appTheme") private var theme = AppTheme.system

    /// Constructs `credentialsStore` first, then `connectivity` wired to it
    /// — `WatchConnectivityManager` needs a live `CredentialsStore` to save
    /// into as soon as it activates, so the two can't be created independently.
    init() {
        let store = CredentialsStore()
        _credentialsStore = State(initialValue: store)
        _connectivity = State(initialValue: WatchConnectivityManager(credentialsStore: store))
    }

    var body: some Scene {
        WindowGroup {
            Group {
                if credentialsStore.hasCredentials {
                    DashboardView()
                } else {
                    PairingPlaceholderView()
                }
            }
            .environment(credentialsStore)
            .preferredColorScheme(theme.colorScheme)
        }
    }
}
