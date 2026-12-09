import SwiftUI

/// The credentialed app's root — a horizontally swipeable three-page pager:
/// the tile dashboard, the station forecast, then (swipe left again) the
/// local forecast. SenseCAP_WeatherApp shows this in place of DashboardView
/// once onboarding is done. On the web dashboard the forecast is a section
/// below the tiles on the same page; there's no room for that on an iPhone
/// screen, so it's a swipe away instead — each page keeps its own
/// NavigationStack/toolbar, same as how DashboardView was already
/// structured before this became a pager.
struct HomeView: View {
    /// Which page of the pager is currently showing (0 = dashboard,
    /// 1 = station forecast, 2 = local forecast).
    @State private var selectedPage = ScreenshotMode.page ?? 0

    var body: some View {
        TabView(selection: $selectedPage) {
            DashboardView()
                .tag(0)
            ForecastView()
                .tag(1)
            LocalForecastView()
                .tag(2)
        }
        .tabViewStyle(.page)
    }
}

#Preview {
    HomeView()
        .environment(CredentialsStore())
}
