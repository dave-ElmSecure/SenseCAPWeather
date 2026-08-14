import SwiftUI

@main
struct WeatherStationApp: App {
    @State private var credentialsStore = CredentialsStore()
    @AppStorage("appTheme") private var theme = AppTheme.system

    var body: some Scene {
        WindowGroup {
            Group {
                if credentialsStore.hasCredentials {
                    DashboardView()
                } else {
                    OnboardingView()
                }
            }
            .environment(credentialsStore)
            .preferredColorScheme(theme.colorScheme)
        }
    }
}
