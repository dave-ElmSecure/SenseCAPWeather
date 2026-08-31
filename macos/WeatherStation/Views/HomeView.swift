import SwiftUI

/// The credentialed app's root. Mirrors ios/SenseCAP_Weather/Views/HomeView.swift's
/// three screens (the tile dashboard, the station forecast, and the local
/// forecast) but as a plain `TabView` rather than a swipeable `.page`-style
/// pager — `PageTabViewStyle` doesn't exist on macOS (there's no
/// swipe-between-screens gesture the way there is on a phone), and a top
/// tab strip is the native, discoverable Mac equivalent (the same pattern
/// System Settings and countless other Mac apps use for "a few top-level
/// panes in one window"), so each screen gets its own tab instead of a swipe.
struct HomeView: View {
    var body: some View {
        TabView {
            DashboardView()
                .tabItem { Label("Dashboard", systemImage: "square.grid.2x2") }
            ForecastView()
                .tabItem { Label("Forecast", systemImage: "cloud.sun") }
            LocalForecastView()
                .tabItem { Label("Local Forecast", systemImage: "location") }
        }
    }
}

#Preview {
    HomeView()
        .environment(CredentialsStore())
}
