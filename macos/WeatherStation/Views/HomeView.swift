import SwiftUI

/// The credentialed app's root. Mirrors ios/WeatherStation/Views/HomeView.swift's
/// two screens (the tile dashboard, then the forecast) but as a plain
/// `TabView` rather than a swipeable `.page`-style pager — `PageTabViewStyle`
/// doesn't exist on macOS (there's no swipe-between-screens gesture the way
/// there is on a phone), and a top tab strip is the native, discoverable Mac
/// equivalent (the same pattern System Settings and countless other Mac
/// apps use for "a few top-level panes in one window"), so each screen gets
/// its own tab instead of a swipe.
struct HomeView: View {
    var body: some View {
        TabView {
            DashboardView()
                .tabItem { Label("Dashboard", systemImage: "square.grid.2x2") }
            ForecastView()
                .tabItem { Label("Forecast", systemImage: "cloud.sun") }
        }
    }
}

#Preview {
    HomeView()
        .environment(CredentialsStore())
}
