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
    /// Which tab is showing (0 = dashboard, 1 = station forecast, 2 = local
    /// forecast); ScreenshotMode can pick the first one (Debug builds only).
    @State private var selectedTab = ScreenshotMode.page ?? 0

    var body: some View {
        TabView(selection: $selectedTab) {
            DashboardView()
                .tabItem { Label("Dashboard", systemImage: "square.grid.2x2") }
                .tag(0)
            ForecastView()
                .tabItem { Label("Forecast", systemImage: "cloud.sun") }
                .tag(1)
            LocalForecastView()
                .tabItem { Label("Local Forecast", systemImage: "location") }
                .tag(2)
        }
        .onAppear { applyScreenshotWindowSize() }
    }
}

extension HomeView {
    /// Resizes the app's window to ScreenshotMode's window size, if set (it's
    /// nil outside Debug builds), keeping its top-left corner in place, and
    /// brings it to the front: launched from a script, the app can start in
    /// the background with its window off screen, where it can't be captured.
    fileprivate func applyScreenshotWindowSize() {
        guard let size = ScreenshotMode.windowSize else { return }
        // The window exists by the next run-loop pass after the first appearance.
        DispatchQueue.main.async {
            guard let window = NSApp.windows.first(where: { $0.canBecomeMain }) else { return }
            let top = window.frame.maxY
            window.setContentSize(size)
            window.setFrameTopLeftPoint(NSPoint(x: window.frame.minX, y: top))
            NSApp.activate()
            window.makeKeyAndOrderFront(nil)
        }
    }
}

#Preview {
    HomeView()
        .environment(CredentialsStore())
}
