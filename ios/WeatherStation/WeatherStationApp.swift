import SwiftUI

@main
struct WeatherStationApp: App {
    @State private var credentialsStore = CredentialsStore()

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
        }
    }
}
