import SwiftUI

@main
struct WeatherStationApp: App {
    @State private var credentialsStore: CredentialsStore
    @State private var connectivity: WatchConnectivityManager
    @AppStorage("appTheme") private var theme = AppTheme.system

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
